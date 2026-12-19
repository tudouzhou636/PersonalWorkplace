import json
import os
import sys
import threading
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

BASE = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1]
DATA = BASE / "data"
ASSETS = Path(__file__).resolve().parents[1] / 'frontend'
LOCK = threading.RLock()
ALIASES = {
    "Jannik Sinner":"辛纳", "Qinwen Zheng":"郑钦文", "Carlos Alcaraz":"阿尔卡拉斯",
    "Novak Djokovic":"德约科维奇", "Iga Swiatek":"斯瓦泰克", "Aryna Sabalenka":"萨巴伦卡",
    "Coco Gauff":"高芙", "Daniil Medvedev":"梅德韦杰夫", "Elena Rybakina":"莱巴金娜",
    "Alexander Zverev":"兹维列夫", "Zhizhen Zhang":"张之臻", "Xinyu Wang":"王欣瑜",
    "Juncheng Shang":"商竣程", "Yibing Wu":"吴易昺", "Mirra Andreeva":"安德烈耶娃"
}


class Config(BaseModel):
    canvas_url: str = 'https://oc.sjtu.edu.cn'
    canvas_token: str = ''
    llm_url: str = 'https://api.openai.com/v1'
    llm_key: str = ''
    model: str = 'gpt-4o-mini'
    ai_briefing: bool = True
    follows: list[str] = []
    interval: int = Field(60, ge=5, le=1440)
    ddl_minutes: int = Field(1440, ge=0, le=43200)
    sport_minutes: int = Field(15, ge=0, le=1440)
    notifications: bool = True

    @field_validator('canvas_url','llm_url')
    @classmethod
    def url(cls, value):
        u = urlparse(value)
        if not u.hostname or u.username or u.query or u.fragment or not (
            u.scheme == 'https' or u.scheme == 'http' and u.hostname in ('localhost','127.0.0.1','::1')
        ):
            raise ValueError('请使用 HTTPS 地址或本机 HTTP 地址')
        return value.rstrip('/')


def atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as tmp:
        tmp.write(text)
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def write(name, obj):
    with LOCK:
        atomic(DATA / name, json.dumps(obj, indent=2, ensure_ascii=False))


def read(name, default):
    with LOCK:
        file = DATA / name
        if not file.exists():
            write(name, default)
        return json.loads(file.read_text(encoding='utf-8-sig'))


def config():
    return Config.model_validate(read('config.json', Config().model_dump()))


def aliases():
    return read('player_aliases.json', ALIASES)
