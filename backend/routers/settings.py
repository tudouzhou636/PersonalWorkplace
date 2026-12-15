from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from .. import config_manager as cm
from ..database import rows

router = APIRouter()
MASK = '••••••••'


class Settings(BaseModel):
    config: cm.Config
    aliases: dict[str,str]


@router.get('/settings')
def settings():
    cfg = cm.config().model_dump()
    for key in ('canvas_token','llm_key'):
        if cfg[key]:
            cfg[key] = MASK
    return dict(config=cfg, aliases=cm.aliases(), path=str(cm.DATA), sync=rows('SELECT * FROM sync'))


@router.put('/settings')
def save(payload: Settings):
    with cm.LOCK:
        cfg, prev = payload.config, cm.config()
        for key, url in [('canvas_token','canvas_url'), ('llm_key','llm_url')]:
            if getattr(cfg,key) == MASK:
                if getattr(cfg,url) != getattr(prev,url):
                    raise HTTPException(400, '更换服务地址时请重新填写或清空对应密钥')
                setattr(cfg,key,getattr(prev,key))
        names = {k.strip():v.strip() for k,v in payload.aliases.items() if k.strip() and v.strip()}
        cfg.follows = list(dict.fromkeys(x.strip() for x in cfg.follows if x.strip()))
        cm.write('config.json', cfg.model_dump())
        if names != cm.aliases():
            cm.write('player_aliases.json', names)
            for cb in on_alias_change:
                cb(names)
    return settings()


on_alias_change = []
