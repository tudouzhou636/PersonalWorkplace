import json
from dataclasses import dataclass
from .tools import REGISTRY
from .library import ALL


@dataclass(frozen=True)
class Limits:
    tools:int=6
    rounds:int=3
    seconds:float=90
    model_timeout:float=30
    context:int=24000
    tokens:int=4000
    repeats:int=1
    lease:float=15


class Stop(Exception):
    pass


def authorize(name,args,scope):
    if name not in REGISTRY:
        raise Stop('invalid')
    spec=REGISTRY[name]
    if not isinstance(args,dict) or set(args)-set(spec.model.model_fields) or 'done' in args:
        raise Stop('invalid')
    if len(json.dumps(args,ensure_ascii=False,default=str))>6000:
        raise Stop('budget')
    if name=='search':
        kinds=[k for k in ALL if k in scope]
        if not kinds or not set(args.get('kinds') or [])<=set(kinds):
            raise Stop('denied')
        args['kinds']=args.get('kinds') or kinds
        if args.get('conflict') and not set(args['kinds'])-{'notes','diary'}:
            raise Stop('denied')
    elif spec.risk not in scope:
        raise Stop('denied')
    return spec.model.model_validate(args).model_dump(mode='json')
