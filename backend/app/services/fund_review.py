"""经费复核转交（接办）领域服务。

业务规则（与需求逐条对应）：

1. 转交复核：值班会计凭「经费接办凭证」处理本经费单；凭证绑定单个经费单与单一接办会计，
   另一笔经费不随接办一起授权；凭证同时写明材料查看权限与签认归属。
2. 同一经费单在任何时点只允许有接办资格的人（当前接办会计）提交复核。
3. 同一复核结论重交只能形成一份有效凭证；退回原因与原服务评价全程可追溯。
4. 旧经费单没有接办凭证时，仍可按原登记编号补领接办凭证。
5. 已经签发的复核不能被转交修改（转交对已签发复核只读）。
6. 服务评价保存补件时检查经费接办凭证；若已有资料开始填写，可由实际会计确认接手后继续，
   并把补件号送回原经费单。
7. 经费签认不能把还待补的项目计入；分项退补在改派前已签收的，归属原经手人。
8. 同一费用项的纸质授权与电子补件两份均有效，但本项只能动用一笔预留（预留核销唯一）。
9. 已经签认的金额不会再次进入付款（签认与付款一一对应）。

数据全部落在内存仓库的四张内部表，函数式入口，路由层不做业务判断。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.fund_review_tables import FUND_REVIEW_TABLES
from app.store import store


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _table(name: str) -> list[dict[str, Any]]:
    """读取内部表；首次访问时挂载到内存仓库，保证测试重置后能重新初始化。"""
    tables = getattr(store, "_review_tables", None)
    if tables is None:
        tables = {key: [dict(row) for row in rows]
                  for key, rows in FUND_REVIEW_TABLES.items()}
        store._review_tables = tables  # type: ignore[attr-defined]
    return tables.setdefault(name, [])


def reset() -> None:
    """测试钩子：清空全部接办/复核/补件/签认数据。"""
    if hasattr(store, "_review_tables"):
        delattr(store, "_review_tables")


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _fund(fund_id: int) -> dict[str, Any] | None:
    return store.find("fund_use", fund_id)


def _eval(eval_id: int) -> dict[str, Any] | None:
    return store.find("service_eval", eval_id)


# ----------------------------------------------------------------------------
# 接办凭证
# ----------------------------------------------------------------------------

def _handovers(fund_id: int) -> list[dict[str, Any]]:
    return [h for h in _table("fund_handover") if h.get("fund_id") == fund_id]


def current_handover(fund_id: int) -> dict[str, Any] | None:
    """返回经费单当前有效的接办凭证（最新一张已确认且未被改派取代的）。"""
    active = [h for h in _handovers(fund_id) if h.get("状态") == "有效"]
    return active[-1] if active else None


def issue_handover(
    fund_id: int,
    accountant: str,
    *,
    material_scope: str = "本经费单全部材料",
    sign_owner: str | None = None,
    fund_code: str | None = None,
) -> dict[str, Any]:
    """转交复核：为经费单签发经费接办凭证。

    - 只绑定当前这一笔经费单，另一笔经费不随接办授权；
    - 旧经费单无凭证时可按原登记编号补领（fund_code 仅用于核对原编号）；
    - 已经签发复核的经费单不能再被转交修改。
    """
    fund = _fund(fund_id)
    if fund is None:
        return {"ok": False, "message": f"经费单 {fund_id} 不存在或已归档"}

    if fund_code is not None and str(fund.get("登记编号", "")) != fund_code:
        return {"ok": False,
                "message": f"原编号 {fund_code} 与经费单 {fund_id} 的登记编号不符，不能补领接办凭证"}

    issued = [r for r in _table("fund_review")
              if r.get("fund_id") == fund_id and r.get("状态") in ("已签发",)]
    if issued:
        return {"ok": False,
                "message": "经费单已有签发的复核凭证，接办转交不能修改已签发复核"}

    rows = _table("fund_handover")
    prior = current_handover(fund_id)
    if prior is not None:
        # 改派：原凭证置为「已改派」，新会计取得唯一接办资格；旧经手人已签收的分项退补保留归属。
        prior["状态"] = "已改派"
        prior["改派时间"] = _now()
        change_note = f"改派自 {prior.get('accountant')}"
    else:
        change_note = "首次接办"

    handover = {
        "id": _next_id(rows),
        "凭证号": f"HAND-{fund_id:04d}-{len(_handovers(fund_id)) + 1:02d}",
        "fund_id": fund_id,
        "fund_code": fund.get("登记编号"),
        "accountant": accountant,
        "材料查看权限": material_scope,
        "签认归属": sign_owner or accountant,
        "状态": "有效",
        "来源": change_note,
        "签发时间": _now(),
        "授权经费单": [fund_id],  # 接办仅授权本笔，不携带其他经费单
    }
    rows.append(handover)
    fund["接办会计"] = accountant
    fund["接办凭证号"] = handover["凭证号"]
    return {"ok": True,
            "message": f"已向 {accountant} 转交经费单 {fund.get('登记编号')} 的复核接办",
            "handover": handover}


def claim_legacy_handover(fund_code: str, accountant: str) -> dict[str, Any]:
    """旧经费单没有接办凭证时，按原登记编号补领。"""
    matches = [f for f in store.rows("fund_use") if str(f.get("登记编号", "")) == fund_code]
    if not matches:
        return {"ok": False, "message": f"按原编号 {fund_code} 未找到经费单"}
    fund = matches[0]
    if current_handover(int(fund["id"])) is not None:
        return {"ok": False, "message": "该经费单已存在有效接办凭证，无需补领"}
    return issue_handover(int(fund["id"]), accountant, fund_code=fund_code)


def _require_accountant(fund_id: int, accountant: str) -> dict[str, Any] | None:
    """校验当前会计对该经费单拥有唯一接办资格；不通过时返回错误响应。"""
    handover = current_handover(fund_id)
    if handover is None:
        return {"ok": False,
                "message": f"经费单 {fund_id} 尚无有效接办凭证，请先转交复核或补领接办凭证"}
    if handover.get("accountant") != accountant:
        return {"ok": False,
                "message": (f"只有当前接办会计 {handover.get('accountant')} 可办理本经费单，"
                            f"{accountant} 无接办资格")}
    return None


# ----------------------------------------------------------------------------
# 补件（退回补件 / 随件纸质授权 / 电子补件）
# ----------------------------------------------------------------------------

def supplements(fund_id: int) -> list[dict[str, Any]]:
    return [s for s in _table("fund_supplement") if s.get("fund_id") == fund_id]


def _supplement(supp_id: int) -> dict[str, Any] | None:
    return next((s for s in _table("fund_supplement") if int(s.get("id", 0)) == supp_id), None)


def save_supplement(
    fund_id: int,
    item: str,
    channel: str,
    accountant: str,
    *,
    amount: float | None = None,
    eval_id: int | None = None,
    return_reason: str = "",
    material_ready: bool = False,
    reserve_only: bool = True,
    received_before_reassign: bool = False,
) -> dict[str, Any]:
    """服务评价/经费侧保存一份补件，保存前检查经费接办凭证。

    channel: paper（随件纸质授权）/ electronic（电子补件）/ return（退回补件）
    若该补件对应资料已开始填写而当前会计不是接办会计，需要实际会计先确认接手。
    纸质授权只允许支付该次上门费用（reserve_only + material_scope 限定）。
    补件号会回写到原经费单与原服务评价，保证可追溯。
    """
    fund = _fund(fund_id)
    if fund is None:
        return {"ok": False, "message": f"经费单 {fund_id} 不存在"}

    handover = current_handover(fund_id)
    if handover is None:
        return {"ok": False,
                "message": "保存补件前未找到经费接办凭证，请先转交复核取得接办资格"}

    rows = _table("fund_supplement")

    # 同一费用项可能已有资料开始填写（如评价经办人先收到退回补件邀请并已开填）。
    # 改派后即使当前会计就是接办会计，也必须先对填写中的补件做「接手确认」才能继续保存。
    # 改派前已随件签收的材料（如纸质授权）属于历史在途资料，不受接手确认拦截。
    existing = [s for s in supplements(fund_id) if s.get("费用项") == item]
    unconfirmed = [s for s in existing
                   if s.get("填写状态") == "填写中" and not s.get("接手确认")]
    if unconfirmed and not received_before_reassign:
        return {"ok": False,
                "message": ("该费用项已有资料开始填写，需由实际接办会计确认接手后才能继续保存补件"),
                "need_confirm_takeover": True}

    # 预留唯一性：同一费用项无论几份有效补件，只能有一笔预留。
    # 退回补件本身不预留，预留由纸质授权/电子补件承载。
    creates_reserve = reserve_only and channel in ("paper", "electronic")
    already_reserved = any(s.get("预留状态") == "已预留" for s in existing)

    supp = {
        "id": _next_id(rows),
        "补件号": f"SUPP-{fund_id:04d}-{len(supplements(fund_id)) + 1:02d}",
        "fund_id": fund_id,
        "fund_code": fund.get("登记编号"),
        "费用项": item,
        "渠道": channel,
        "金额": amount,
        "accountant": accountant,
        "eval_id": eval_id,
        "退回原因": return_reason,
        "原评价编号": (_eval(eval_id).get("登记编号") if eval_id and _eval(eval_id) else ""),
        "材料是否齐备": material_ready,
        "填写状态": "已齐备" if material_ready else "填写中",
        "预留状态": "已预留" if (creates_reserve and not already_reserved) else (
            "共用预留" if (creates_reserve and already_reserved) else "未预留"),
        "预留归属": (accountant if (creates_reserve and not already_reserved)
                  else (existing[0].get("预留归属") if already_reserved else accountant)),
        "授权范围": "仅限该次上门费用" if channel == "paper" else "电子补件常规范围",
        "改派前已签收": received_before_reassign,
        # 分项退补在改派前已签收的，签收归属锁定原经手人，后续接手不改归属。
        "签收归属": ((_first_receiver(fund_id, item) or accountant)
                  if received_before_reassign
                  else handover.get("accountant")),
        "保存时间": _now(),
    }
    rows.append(supp)

    # 补件号送回原经费单与原服务评价。
    fund.setdefault("补件号列表", []).append(supp["补件号"])
    if eval_id is not None:
        ev = _eval(eval_id)
        if ev is not None:
            ev.setdefault("关联补件号", []).append(supp["补件号"])
            ev["关联经费单ID"] = fund_id
            if return_reason:
                ev.setdefault("退回原因记录", []).append(return_reason)

    return {"ok": True,
            "message": f"补件 {supp['补件号']} 已保存并回传经费单 {fund.get('登记编号')}",
            "supplement": supp}


def _first_receiver(fund_id: int, item: str) -> str:
    for s in supplements(fund_id):
        if s.get("费用项") == item and s.get("改派前已签收"):
            return str(s.get("accountant"))
    return ""


def confirm_takeover(supp_id: int, accountant: str) -> dict[str, Any]:
    """实际会计确认接手一份已开始填写的补件，之后可继续填写并保存。"""
    supp = _supplement(supp_id)
    if supp is None:
        return {"ok": False, "message": f"补件 {supp_id} 不存在"}
    err = _require_accountant(int(supp["fund_id"]), accountant)
    if err:
        return err
    supp["accountant"] = accountant
    supp["接手确认"] = True
    supp["接手时间"] = _now()
    supp["填写状态"] = "填写中"
    return {"ok": True, "message": f"{accountant} 已确认接手补件 {supp['补件号']}", "supplement": supp}


def complete_supplement(supp_id: int, accountant: str) -> dict[str, Any]:
    """补件材料齐备：解除该费用项的待补状态。"""
    supp = _supplement(supp_id)
    if supp is None:
        return {"ok": False, "message": f"补件 {supp_id} 不存在"}
    err = _require_accountant(int(supp["fund_id"]), accountant)
    if err:
        return err
    supp["材料是否齐备"] = True
    supp["填写状态"] = "已齐备"
    return {"ok": True, "message": f"补件 {supp['补件号']} 材料已齐备", "supplement": supp}


def item_pending(fund_id: int, item: str) -> bool:
    """费用项是否仍待补：只要该费用项还有一份补件材料未齐备，即不得计入签认。

    纸质授权/电子补件到齐并不会替仍在补件的退回项解套。
    """
    items = [s for s in supplements(fund_id) if s.get("费用项") == item]
    if not items:
        return False
    return any(not s.get("材料是否齐备") for s in items)


# ----------------------------------------------------------------------------
# 复核凭证
# ----------------------------------------------------------------------------

def reviews(fund_id: int) -> list[dict[str, Any]]:
    return [r for r in _table("fund_review") if r.get("fund_id") == fund_id]


def submit_review(
    fund_id: int,
    accountant: str,
    conclusion: str,
    *,
    eval_id: int | None = None,
    return_reason: str = "",
) -> dict[str, Any]:
    """提交经费复核。只有当前接办会计可提交；同一结论重交只保留一张有效凭证。"""
    fund = _fund(fund_id)
    if fund is None:
        return {"ok": False, "message": f"经费单 {fund_id} 不存在"}
    err = _require_accountant(fund_id, accountant)
    if err:
        return err

    # 已经签发的复核不能被转交/重交修改。
    already_issued = [r for r in reviews(fund_id) if r.get("状态") == "已签发"]
    if already_issued:
        return {"ok": False,
                "message": "该经费单已有签发复核，不能再次提交修改",
                "review": already_issued[0]}

    rows = _table("fund_review")

    # 同一复核结论重交：复用既有凭证，不产生第二张有效凭证；退回原因留痕。
    same = next((r for r in reviews(fund_id)
                 if r.get("结论") == conclusion and r.get("状态") == "待签发"), None)
    eval_ref = _eval(eval_id) if eval_id is not None else None
    if same is not None:
        same["重交次数"] = int(same.get("重交次数", 0)) + 1
        if return_reason:
            same.setdefault("退回原因", []).append(return_reason)
        same["最近提交时间"] = _now()
        return {"ok": True,
                "message": f"同一结论「{conclusion}」重交，已并入复核凭证 {same['凭证号']}（仍只有一份有效凭证）",
                "review": same,
                "deduped": True}

    review = {
        "id": _next_id(rows),
        "凭证号": f"REV-{fund_id:04d}-{len(reviews(fund_id)) + 1:02d}",
        "fund_id": fund_id,
        "fund_code": fund.get("登记编号"),
        "accountant": accountant,
        "结论": conclusion,
        "状态": "待签发",
        "eval_id": eval_id,
        "原评价编号": eval_ref.get("登记编号") if eval_ref else "",
        "原评价摘要": (f"评分 {eval_ref.get('评分')} / {eval_ref.get('反馈建议')}"
                   if eval_ref else ""),
        "退回原因": [return_reason] if return_reason else [],
        "重交次数": 0,
        "提交时间": _now(),
    }
    rows.append(review)
    return {"ok": True, "message": f"复核凭证 {review['凭证号']} 已提交待签发", "review": review}


def issue_review(fund_id: int, review_id: int, accountant: str) -> dict[str, Any]:
    """签发复核：签发后冻结，转交也不能修改。"""
    review = next((r for r in reviews(fund_id) if int(r.get("id", 0)) == review_id), None)
    if review is None:
        return {"ok": False, "message": f"复核 {review_id} 不存在"}
    err = _require_accountant(fund_id, accountant)
    if err:
        return err
    if review.get("状态") == "已签发":
        return {"ok": False, "message": "复核已签发，不能重复签发或修改"}
    review["状态"] = "已签发"
    review["签发时间"] = _now()
    review["签发人"] = accountant
    return {"ok": True, "message": f"复核凭证 {review['凭证号']} 已签发并冻结", "review": review}


# ----------------------------------------------------------------------------
# 经费签认与分项付款
# ----------------------------------------------------------------------------

def signoffs(fund_id: int) -> list[dict[str, Any]]:
    return [g for g in _table("fund_signoff") if g.get("fund_id") == fund_id]


def sign_amount(
    fund_id: int,
    item: str,
    amount: float,
    accountant: str,
) -> dict[str, Any]:
    """分项签认一笔金额。待补项目不得计入；同一分项不重复签认。"""
    fund = _fund(fund_id)
    if fund is None:
        return {"ok": False, "message": f"经费单 {fund_id} 不存在"}
    err = _require_accountant(fund_id, accountant)
    if err:
        return err

    # 待补项不得计入签认。
    if item_pending(fund_id, item):
        return {"ok": False,
                "message": f"费用项「{item}」仍有待补材料，不能计入经费签认",
                "blocked_pending": True}

    # 金额不超过经费单总额。
    signed = sum(float(g.get("金额", 0)) for g in signoffs(fund_id) if g.get("类型") == "签认")
    total = float(fund.get("金额", 0))
    if signed + amount > total + 1e-9:
        return {"ok": False,
                "message": f"签认 {amount} 元后累计 {signed + amount} 元，超出经费单总额 {total} 元"}

    rows = _table("fund_signoff")
    existing = next((g for g in signoffs(fund_id)
                     if g.get("费用项") == item and g.get("类型") == "签认"), None)
    if existing is not None:
        return {"ok": False,
                "message": f"费用项「{item}」已签认 {existing.get('金额')} 元，不能重复签认",
                "signoff": existing}

    signoff = {
        "id": _next_id(rows),
        "签认号": f"SIGN-{fund_id:04d}-{len(signoffs(fund_id)) + 1:02d}",
        "fund_id": fund_id,
        "费用项": item,
        "金额": amount,
        "类型": "签认",
        "accountant": accountant,
        "签认归属": (current_handover(fund_id) or {}).get("签认归属", accountant),
        "状态": "已签认待付",
        "时间": _now(),
    }
    rows.append(signoff)
    return {"ok": True, "message": f"已签认 {item} {amount} 元，待付款", "signoff": signoff}


def pay_items(fund_id: int, accountant: str, items: list[str] | None = None) -> dict[str, Any]:
    """分项付款：只支付已签认且未付款、且费用项不在待补状态的金额；已签认的不会重复付款。

    同时核销该费用项唯一一笔预留（纸质授权与电子补件共用时仅核销一次）。
    """
    fund = _fund(fund_id)
    if fund is None:
        return {"ok": False, "message": f"经费单 {fund_id} 不存在"}
    err = _require_accountant(fund_id, accountant)
    if err:
        return err

    rows = _table("fund_signoff")
    paid_records: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for signoff in signoffs(fund_id):
        if signoff.get("类型") != "签认":
            continue
        item = str(signoff.get("费用项"))
        if items is not None and item not in items:
            continue
        if signoff.get("状态") == "已付款":
            skipped.append({"费用项": item, "原因": "已付款，不重复支付"})
            continue
        if item_pending(fund_id, item):
            skipped.append({"费用项": item, "原因": "材料待补，暂不付款"})
            continue

        signoff["状态"] = "已付款"
        signoff["付款时间"] = _now()
        pay = {
            "id": _next_id(rows),
            "付款号": f"PAY-{fund_id:04d}-{len(paid_records) + 1:02d}",
            "fund_id": fund_id,
            "费用项": item,
            "金额": signoff.get("金额"),
            "类型": "付款",
            "accountant": accountant,
            "关联签认号": signoff.get("签认号"),
            "时间": _now(),
        }
        rows.append(pay)
        paid_records.append(pay)
        _consume_reserve(fund_id, item)

    total_paid = sum(float(p.get("金额", 0)) for p in paid_records)
    return {"ok": True,
            "message": f"本次付款 {len(paid_records)} 笔共 {total_paid} 元",
            "paid": paid_records,
            "skipped": skipped,
            "paid_total": total_paid}


def _consume_reserve(fund_id: int, item: str) -> None:
    """预留核销：同一费用项只动用一笔预留，纸质/电子两份补件共用，核销一次即冻结。"""
    target = None
    for supp in supplements(fund_id):
        if supp.get("费用项") != item:
            continue
        if supp.get("预留状态") == "已预留":
            target = supp
            break
        if target is None and supp.get("预留状态") == "共用预留":
            target = next((s for s in supplements(fund_id)
                           if s.get("费用项") == item and s.get("预留状态") == "已预留"), None)
    if target is not None:
        target["预留状态"] = "已核销"
        target["核销时间"] = _now()
        for supp in supplements(fund_id):
            if supp.get("费用项") == item and supp is not target and supp.get("预留状态") == "共用预留":
                supp["预留状态"] = "随主预留核销"


# ----------------------------------------------------------------------------
# 对账视图：回答“谁能核销预留 / 应退给谁 / 已签认会不会再付款”
# ----------------------------------------------------------------------------

def reconcile(fund_id: int) -> dict[str, Any]:
    fund = _fund(fund_id)
    if fund is None:
        return {"ok": False, "message": f"经费单 {fund_id} 不存在"}

    handover = current_handover(fund_id)
    # 应退给谁：改派前已签收的分项退补归原经手人（以锁定的签收归属为准，接手不改归属），
    # 同一费用项只列一条；没有改派前签收记录的，退当前接办会计。
    refund_by_item: dict[str, dict[str, Any]] = {}
    for supp in supplements(fund_id):
        if not supp.get("改派前已签收"):
            continue
        item = str(supp.get("费用项"))
        refund_by_item.setdefault(item, {
            "费用项": item,
            "补件号": supp.get("补件号"),
            "应退给": supp.get("签收归属") or supp.get("accountant"),
            "依据": "改派前已由原经手人签收分项退补",
        })
    refund_targets = list(refund_by_item.values())
    if not refund_targets and handover is not None:
        refund_targets.append({
            "费用项": "*",
            "补件号": "",
            "应退给": handover.get("accountant"),
            "依据": "无改派前签收记录，退当前接办会计",
        })

    reserves = []
    for supp in supplements(fund_id):
        if supp.get("预留状态") in ("已预留", "共用预留", "已核销", "随主预留核销"):
            reserves.append({
                "补件号": supp.get("补件号"),
                "费用项": supp.get("费用项"),
                "渠道": supp.get("渠道"),
                "预留状态": supp.get("预留状态"),
                "预留归属": supp.get("预留归属"),
                "可核销人": handover.get("accountant") if handover else None,
            })

    signoff_view = [{
        "签认号": g.get("签认号"),
        "费用项": g.get("费用项"),
        "金额": g.get("金额"),
        "状态": g.get("状态"),
        "是否会再次付款": g.get("状态") == "已签认待付",
    } for g in signoffs(fund_id) if g.get("类型") == "签认"]

    return {
        "ok": True,
        "fund_id": fund_id,
        "fund_code": fund.get("登记编号"),
        "当前接办会计": handover.get("accountant") if handover else None,
        "接办凭证号": handover.get("凭证号") if handover else None,
        "预留": reserves,
        "应退归属": refund_targets,
        "签认明细": signoff_view,
        "已付款总额": sum(float(g.get("金额", 0)) for g in signoffs(fund_id)
                          if g.get("类型") == "付款"),
    }
