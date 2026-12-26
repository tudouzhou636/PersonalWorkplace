from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from .. import config_manager as cm
from ..database import rows

router = APIRouter()
MASK = '••••••••'


class Settings(BaseModel):
    config: cm.Config
    aliases: dict[str,str]


class SportsSettings(BaseModel):
    follows: list[str]
    sport_minutes: int = Field(ge=0,le=1440)
    aliases: dict[str,str]


@router.get('/sports/settings')
def sports_settings():
    cfg = cm.config()
    return dict(follows=cfg.follows, sport_minutes=cfg.sport_minutes, aliases=cm.aliases(),
                notifications=cfg.notifications, sync=rows("SELECT * FROM sync WHERE source IN ('F1','网球')"))


@router.put('/sports/settings')
def save_sports(payload: SportsSettings):
    with cm.LOCK:
        cfg = cm.config()
        cfg.follows = payload.follows
        cfg.sport_minutes = payload.sport_minutes
        save_preferences(cfg, payload.aliases)
        return sports_settings()


@router.put('/settings/workspace')
def save_workspace(cfg: cm.Config):
    return save_config(cfg)


@router.get('/settings')
def settings():
    cfg = cm.config().model_dump()
    for key in ('canvas_token','llm_key'):
        if cfg[key]:
            cfg[key] = MASK
    return dict(config=cfg, aliases=cm.aliases(), path=str(cm.DATA), sync=rows('SELECT * FROM sync'))


@router.put('/settings')
def save(payload: Settings):
    return save_config(payload.config, payload.aliases)


def save_config(cfg, aliases=None):
    with cm.LOCK:
        prev = cm.config()
        # An older settings client may omit this independent permission.
        if 'ai_briefing' not in cfg.model_fields_set:
            cfg.ai_briefing = prev.ai_briefing
        for key, url in [('canvas_token','canvas_url'), ('llm_key','llm_url')]:
            if getattr(cfg,key) == MASK:
                if getattr(cfg,url) != getattr(prev,url):
                    raise HTTPException(400, '更换服务地址时请重新填写或清空对应密钥')
                setattr(cfg,key,getattr(prev,key))
        if aliases is None:
            cfg.follows, cfg.sport_minutes = prev.follows, prev.sport_minutes
            cm.write('config.json', cfg.model_dump())
        else:
            save_preferences(cfg, aliases)
    return settings()


def save_preferences(cfg, aliases):
    names = {k.strip():v.strip() for k,v in aliases.items() if k.strip() and v.strip()}
    cfg.follows = list(dict.fromkeys(x.strip() for x in cfg.follows if x.strip()))
    cm.write('config.json', cfg.model_dump())
    if names != cm.aliases():
        cm.write('player_aliases.json', names)
        for cb in on_alias_change:
            cb(names)


on_alias_change = []
