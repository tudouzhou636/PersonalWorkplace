"""Shared registry. No mutating operation is exposed to the planner."""
from dataclasses import dataclass
from .assistant import tool
from .library import Search, Reading, search, read_assignment
from .study import Study, draft
from ..database import stamp
from ..routers.schedule import Event
from ..routers.mail import MailQuery, Report, report


@dataclass(frozen=True)
class Spec:
    label: str
    model: type
    risk: str
    seconds: float = 5
    size: int = 24000
    readonly: bool = True


REGISTRY = {
    'search': Spec('检索本地记录', Search, 'sources'),
    'mail_search': Spec('检索邮件缓存', MailQuery, 'mail'),
    'mail_daily': Spec('汇总当日重要邮件', Report, 'mail'),
    'read': Spec('读取 Canvas 要求和附件，追问可留空', Reading, 'canvas', 20, 36000),
    'study': Spec('结合课表起草学习计划', Study, 'study'),
    'event': Spec('起草单项日程', Event, 'event', 2),
}


def schemas(names=None):
    return [tool(k,v.label,v.model) for k,v in REGISTRY.items() if names is None or k in names]


def execute(name,args,previous='',allowed=None,check=lambda:None):
    obj=REGISTRY[name].model.model_validate(args)
    if name=='search':
        return search(obj)
    if name=='read':
        return read_assignment(obj,previous,check,allowed)
    if name=='study':
        return draft(obj,allowed)
    if name=='mail_search':
        return report(obj)
    if name=='mail_daily':
        return {**report(MailQuery(day=obj.day),True),'mail_daily':True}
    return dict(text='请核对这条日程，确认后加入日程表。',
                plan=[dict(title=obj.title,start=stamp(obj.start),end=stamp(obj.end),
                           category=obj.category,location=obj.location,reminder=obj.reminder)])
