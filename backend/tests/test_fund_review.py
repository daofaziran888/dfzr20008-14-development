"""经费复核转交（接办）领域端到端测试。

完整复现需求场景：
- 经费单 100 元 = 无争议 70 元 + 待补评价 30 元；
- 经手人甲提交退回尚未确认，领班改派给乙；
- 评价经办人已开始填写 30 元退回补件，乙先签认 70 元；
- 甲改派前已签收分项退补，随件纸质授权仅限该次上门费；乙收到同项电子补件；
- 两份补件都有效但只能动用一笔预留；
- 两份补件到齐、甲退回仍未确认时办一次分项付款；
- 对账：谁核销预留、应退给谁、已签 70 元不会重复付款。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

API = "/api/fund-review"


def _create_fund(client: TestClient, amount: float = 100.0) -> int:
    resp = client.post("/api/business/record-fund", params={
        "project": "上门服务经费", "amount": amount, "date": "2025-11-30"})
    assert resp.json()["ok"] is True
    return int(resp.json()["fund_id"])


def _create_eval(client: TestClient) -> int:
    resp = client.post("/api/business/rate-clean", params={
        "evaluator": "李奶奶", "clean_id": 1, "score": 4, "feedback": "总体满意，上门费待核"})
    assert resp.json()["ok"] is True
    return int(resp.json()["eval_id"])


class TestHandover:
    """接办凭证与办理权限。"""

    def test_handover_binds_single_fund_and_accountant(self, client, seed_store):
        fid = _create_fund(client)
        resp = client.post(f"{API}/handovers", json={
            "fund_id": fid, "accountant": "值班会计甲",
            "material_scope": "本经费单全部材料", "sign_owner": "值班会计甲"})
        data = resp.json()
        assert data["ok"] is True
        h = data["handover"]
        assert h["accountant"] == "值班会计甲"
        assert h["授权经费单"] == [fid]  # 另一笔经费不随接办授权
        assert h["材料查看权限"] == "本经费单全部材料"
        assert h["签认归属"] == "值班会计甲"

    def test_non_accountant_cannot_submit_review(self, client, seed_store):
        fid = _create_fund(client)
        client.post(f"{API}/handovers", json={"fund_id": fid, "accountant": "值班会计甲"})
        # 丙没有接办资格，不能提交复核
        resp = client.post(f"{API}/reviews", json={
            "fund_id": fid, "accountant": "无关会计丙", "conclusion": "核对无误"})
        assert resp.json()["ok"] is False
        assert "接办资格" in resp.json()["message"]

    def test_reassign_revokes_old_and_grants_new(self, client, seed_store):
        fid = _create_fund(client)
        client.post(f"{API}/handovers", json={"fund_id": fid, "accountant": "值班会计甲"})
        # 改派给乙
        resp = client.post(f"{API}/handovers", json={"fund_id": fid, "accountant": "值班会计乙"})
        assert resp.json()["ok"] is True
        # 甲已失去资格
        resp = client.post(f"{API}/reviews", json={
            "fund_id": fid, "accountant": "值班会计甲", "conclusion": "核对无误"})
        assert resp.json()["ok"] is False
        # 乙取得唯一资格
        resp = client.post(f"{API}/reviews", json={
            "fund_id": fid, "accountant": "值班会计乙", "conclusion": "核对无误"})
        assert resp.json()["ok"] is True
        hand = client.get(f"{API}/handovers/{fid}").json()["handover"]
        assert hand["accountant"] == "值班会计乙"

    def test_issued_review_cannot_be_modified_by_transfer(self, client, seed_store):
        fid = _create_fund(client)
        client.post(f"{API}/handovers", json={"fund_id": fid, "accountant": "值班会计甲"})
        rev = client.post(f"{API}/reviews", json={
            "fund_id": fid, "accountant": "值班会计甲", "conclusion": "核对无误"}).json()["review"]
        client.post(f"{API}/reviews/issue", json={
            "fund_id": fid, "review_id": rev["id"], "accountant": "值班会计甲"})
        # 已签发后再转交，应被拒绝
        resp = client.post(f"{API}/handovers", json={"fund_id": fid, "accountant": "值班会计乙"})
        assert resp.json()["ok"] is False
        assert "已签发" in resp.json()["message"]
        # 重交同样被拒绝
        resp = client.post(f"{API}/reviews", json={
            "fund_id": fid, "accountant": "值班会计甲", "conclusion": "核对无误"})
        assert resp.json()["ok"] is False

    def test_legacy_fund_claim_by_original_code(self, client, seed_store):
        # 种子经费单 FUND-0003 没有接办凭证，可按原编号补领
        resp = client.post(f"{API}/handovers/claim-legacy", json={
            "fund_code": "FUND-0003", "accountant": "值班会计甲"})
        assert resp.json()["ok"] is True
        assert resp.json()["handover"]["fund_code"] == "FUND-0003"
        # 重复补领被拒绝
        resp = client.post(f"{API}/handovers/claim-legacy", json={
            "fund_code": "FUND-0003", "accountant": "值班会计乙"})
        assert resp.json()["ok"] is False
        # 错误编号不能补领
        resp = client.post(f"{API}/handovers", json={
            "fund_id": 3, "accountant": "值班会计乙", "fund_code": "WRONG-9999"})
        assert resp.json()["ok"] is False


class TestReviewDedupAndTraceability:
    """复核凭证唯一性与可追溯。"""

    def test_same_conclusion_resubmit_keeps_single_voucher(self, client, seed_store):
        fid = _create_fund(client)
        eval_id = _create_eval(client)
        client.post(f"{API}/handovers", json={"fund_id": fid, "accountant": "值班会计甲"})
        first = client.post(f"{API}/reviews", json={
            "fund_id": fid, "accountant": "值班会计甲", "conclusion": "退回补件",
            "eval_id": eval_id, "return_reason": "上门费凭证缺失"}).json()
        again = client.post(f"{API}/reviews", json={
            "fund_id": fid, "accountant": "值班会计甲", "conclusion": "退回补件",
            "eval_id": eval_id, "return_reason": "仍缺纸质授权"}).json()
        assert again["ok"] is True
        assert again.get("deduped") is True
        assert again["review"]["凭证号"] == first["review"]["凭证号"]
        assert again["review"]["重交次数"] == 1
        # 退回原因与原评价均可追溯
        assert "上门费凭证缺失" in again["review"]["退回原因"]
        assert again["review"]["原评价编号"].startswith("SERV-")
        reviews = client.get(f"{API}/reviews/{fid}").json()["items"]
        assert len(reviews) == 1  # 只有一份有效凭证

    def test_different_conclusions_are_separate_vouchers(self, client, seed_store):
        fid = _create_fund(client)
        client.post(f"{API}/handovers", json={"fund_id": fid, "accountant": "值班会计甲"})
        client.post(f"{API}/reviews", json={
            "fund_id": fid, "accountant": "值班会计甲", "conclusion": "退回补件"})
        resp = client.post(f"{API}/reviews", json={
            "fund_id": fid, "accountant": "值班会计甲", "conclusion": "核对无误"})
        assert resp.json()["ok"] is True
        assert len(client.get(f"{API}/reviews/{fid}").json()["items"]) == 2


class TestSupplementAndSignoff:
    """补件接办、待补拦截、预留唯一。"""

    def test_save_supplement_requires_handover(self, client, seed_store):
        fid = _create_fund(client)
        resp = client.post(f"{API}/supplements", json={
            "fund_id": fid, "item": "上门费", "channel": "electronic",
            "accountant": "值班会计甲"})
        assert resp.json()["ok"] is False
        assert "接办凭证" in resp.json()["message"]

    def test_in_progress_supplement_needs_takeover_confirmation(self, client, seed_store):
        fid = _create_fund(client)
        eval_id = _create_eval(client)
        # 甲接办，评价经办人开始填写退回补件（材料未齐 → 填写中）
        client.post(f"{API}/handovers", json={"fund_id": fid, "accountant": "值班会计甲"})
        client.post(f"{API}/supplements", json={
            "fund_id": fid, "item": "上门费30", "channel": "return",
            "accountant": "值班会计甲", "amount": 30.0, "eval_id": eval_id,
            "return_reason": "上门费凭证待补", "material_ready": False})
        # 领班改派给乙
        client.post(f"{API}/handovers", json={"fund_id": fid, "accountant": "值班会计乙"})
        # 乙直接保存同项补件 → 需先确认接手
        resp = client.post(f"{API}/supplements", json={
            "fund_id": fid, "item": "上门费30", "channel": "electronic",
            "accountant": "值班会计乙", "amount": 30.0})
        assert resp.json()["ok"] is False
        assert resp.json().get("need_confirm_takeover") is True

    def test_pending_item_cannot_be_signed(self, client, seed_store):
        fid = _create_fund(client)
        eval_id = _create_eval(client)
        client.post(f"{API}/handovers", json={"fund_id": fid, "accountant": "值班会计甲"})
        client.post(f"{API}/supplements", json={
            "fund_id": fid, "item": "上门费30", "channel": "return",
            "accountant": "值班会计甲", "amount": 30.0, "eval_id": eval_id,
            "material_ready": False})
        # 待补的 30 元签认失败
        resp = client.post(f"{API}/signoffs", json={
            "fund_id": fid, "item": "上门费30", "amount": 30.0,
            "accountant": "值班会计甲"})
        assert resp.json()["ok"] is False
        assert resp.json().get("blocked_pending") is True
        # 无争议的 70 元可以签认
        resp = client.post(f"{API}/signoffs", json={
            "fund_id": fid, "item": "无争议70", "amount": 70.0,
            "accountant": "值班会计甲"})
        assert resp.json()["ok"] is True


class TestFullScenario:
    """完整故事线：改派、双补件、单预留、签认、付款、对账。"""

    def _setup(self, client: TestClient):
        fid = _create_fund(client, 100.0)
        eval_id = _create_eval(client)

        # 甲接办；甲提交退回（未确认），评价经办人已开始填写 30 元退回补件
        client.post(f"{API}/handovers", json={
            "fund_id": fid, "accountant": "值班会计甲",
            "material_scope": "本经费单全部材料", "sign_owner": "值班会计甲"})
        r = client.post(f"{API}/supplements", json={
            "fund_id": fid, "item": "上门费30", "channel": "return",
            "accountant": "值班会计甲", "amount": 30.0, "eval_id": eval_id,
            "return_reason": "上门费凭证待补", "material_ready": False,
            "received_before_reassign": True})
        return_supp = r.json()["supplement"]
        # 复核结论“退回”，记录退回原因与原评价
        client.post(f"{API}/reviews", json={
            "fund_id": fid, "accountant": "值班会计甲", "conclusion": "退回补件",
            "eval_id": eval_id, "return_reason": "上门费凭证待补"})

        # 随件纸质授权：仅限该次上门费用，改派前已由甲签收
        client.post(f"{API}/supplements", json={
            "fund_id": fid, "item": "上门费30", "channel": "paper",
            "accountant": "值班会计甲", "amount": 30.0,
            "reserve_only": True, "received_before_reassign": True,
            "material_ready": True})

        # 领班在甲退回尚未确认时改派给乙
        client.post(f"{API}/handovers", json={
            "fund_id": fid, "accountant": "值班会计乙",
            "material_scope": "本经费单全部材料", "sign_owner": "值班会计乙"})

        # 乙保存电子补件前，先确认接手那份已开始填写的退回补件
        takeover = client.post(f"{API}/supplements/{return_supp['id']}/takeover",
                               json={"supplement_id": return_supp["id"],
                                     "accountant": "值班会计乙"})
        assert takeover.json()["ok"] is True
        # 乙收到同一项费用的电子补件（与纸质授权同项）
        elec = client.post(f"{API}/supplements", json={
            "fund_id": fid, "item": "上门费30", "channel": "electronic",
            "accountant": "值班会计乙", "amount": 30.0,
            "reserve_only": True, "material_ready": True})
        assert elec.json()["ok"] is True
        return fid, eval_id, return_supp, elec.json()["supplement"]

    def test_two_valid_supplements_share_one_reserve(self, client, seed_store):
        fid, _, paper_flow, elec = self._setup(client)
        supps = client.get(f"{API}/supplements/{fid}").json()["items"]
        item_supps = [s for s in supps if s["费用项"] == "上门费30"]
        # 纸质与电子两份均有效
        assert {s["渠道"] for s in item_supps} >= {"paper", "electronic"}
        # 但只有一笔“已预留”，其余共用该预留
        reserved = [s for s in item_supps if s["预留状态"] == "已预留"]
        assert len(reserved) == 1
        assert elec["预留状态"] in ("共用预留", "已预留")
        # 纸质授权范围被限定为该次上门费用
        paper = next(s for s in item_supps if s["渠道"] == "paper")
        assert paper["授权范围"] == "仅限该次上门费用"

    def test_signoff_70_then_payment_does_not_double_pay(self, client, seed_store):
        fid, _, return_supp, _ = self._setup(client)

        # 新管理人先签认无争议 70 元（30 元仍待补，不会被计入）
        sign = client.post(f"{API}/signoffs", json={
            "fund_id": fid, "item": "无争议70", "amount": 70.0,
            "accountant": "值班会计乙"})
        assert sign.json()["ok"] is True
        # 待补的 30 元此时签认失败
        blocked = client.post(f"{API}/signoffs", json={
            "fund_id": fid, "item": "上门费30", "amount": 30.0,
            "accountant": "值班会计乙"})
        assert blocked.json()["ok"] is False
        # 签认失败后仍可查回已经接手的补件
        got = client.get(f"{API}/supplements/{fid}").json()["items"]
        assert any(s["补件号"] == return_supp["补件号"] for s in got)

        # 让两份补件同时到齐（退回补件材料齐备），甲退回结果仍未确认
        client.post(f"{API}/supplements/{return_supp['id']}/complete",
                    json={"supplement_id": return_supp["id"], "accountant": "值班会计乙"})
        # 现在 30 元可以签认
        sign30 = client.post(f"{API}/signoffs", json={
            "fund_id": fid, "item": "上门费30", "amount": 30.0,
            "accountant": "值班会计乙"})
        assert sign30.json()["ok"] is True

        # 办一次分项付款（两项都付）
        pay = client.post(f"{API}/payments", json={
            "fund_id": fid, "accountant": "值班会计乙"}).json()
        assert pay["ok"] is True
        assert pay["paid_total"] == 100.0
        # 再办一次付款：已签认的 70 元不会再次进入付款
        again = client.post(f"{API}/payments", json={
            "fund_id": fid, "accountant": "值班会计乙"}).json()
        assert again["paid_total"] == 0
        assert all("已付款" in s["原因"] for s in again["skipped"])

    def test_reconcile_answers_three_questions(self, client, seed_store):
        fid, _, _, _ = self._setup(client)
        client.post(f"{API}/signoffs", json={
            "fund_id": fid, "item": "无争议70", "amount": 70.0,
            "accountant": "值班会计乙"})
        rec = client.get(f"{API}/reconcile/{fid}").json()
        assert rec["ok"] is True

        # 1) 谁能核销该预留：当前接办会计乙
        assert rec["当前接办会计"] == "值班会计乙"
        assert all(r["可核销人"] == "值班会计乙" for r in rec["预留"])

        # 2) 应退给谁：改派前已签收的分项退补归原经手人甲
        refund = next(r for r in rec["应退归属"] if r["费用项"] == "上门费30")
        assert refund["应退给"] == "值班会计甲"
        assert "改派前" in refund["依据"]

        # 3) 已签过的 70 元：付款前处于待付，付款后不会再付
        sign70 = next(s for s in rec["签认明细"] if s["费用项"] == "无争议70")
        assert sign70["是否会再次付款"] is True
        client.post(f"{API}/payments", json={
            "fund_id": fid, "accountant": "值班会计乙"})
        rec2 = client.get(f"{API}/reconcile/{fid}").json()
        sign70_after = next(s for s in rec2["签认明细"] if s["费用项"] == "无争议70")
        assert sign70_after["状态"] == "已付款"
        assert sign70_after["是否会再次付款"] is False

    def test_reserve_consumed_once_after_payment(self, client, seed_store):
        fid, _, return_supp, _ = self._setup(client)
        client.post(f"{API}/supplements/{return_supp['id']}/complete",
                    json={"supplement_id": return_supp["id"], "accountant": "值班会计乙"})
        client.post(f"{API}/signoffs", json={
            "fund_id": fid, "item": "上门费30", "amount": 30.0,
            "accountant": "值班会计乙"})
        client.post(f"{API}/payments", json={
            "fund_id": fid, "accountant": "值班会计乙", "items": ["上门费30"]})
        rec = client.get(f"{API}/reconcile/{fid}").json()
        item_reserves = [r for r in rec["预留"] if r["费用项"] == "上门费30"]
        # 两份补件对应一笔预留，核销后只有一个“已核销”，另一个随主预留核销
        statuses = {r["预留状态"] for r in item_reserves}
        assert "已核销" in statuses
        assert sum(1 for r in item_reserves if r["预留状态"] == "已核销") == 1

    def test_supplement_number_flows_back_to_fund_and_eval(self, client, seed_store):
        fid, eval_id, _, _ = self._setup(client)
        fund = client.get(f"/api/fund_use/{fid}").json()
        ev = client.get(f"/api/service_eval/{eval_id}").json()
        assert fund.get("补件号列表"), "补件号应回写原经费单"
        assert ev.get("关联补件号"), "补件号应回写原服务评价"
        assert ev.get("关联经费单ID") == fid
        assert "上门费凭证待补" in ev.get("退回原因记录", [])

    def test_other_fund_not_authorized_by_handover(self, client, seed_store):
        # 接办经费单 A 不授予经费单 B 的办理资格
        fund_a = _create_fund(client)
        fund_b = _create_fund(client)
        client.post(f"{API}/handovers", json={"fund_id": fund_a, "accountant": "值班会计甲"})
        resp = client.post(f"{API}/reviews", json={
            "fund_id": fund_b, "accountant": "值班会计甲", "conclusion": "核对无误"})
        assert resp.json()["ok"] is False
        assert "接办凭证" in resp.json()["message"]
