# 经费复核转交（接办）领域的数据表与种子。
#
# 四张内部表（不挂通用资源路由，只由 fund_review 领域服务读写）：
#   fund_handover    经费接办凭证：一次转交/改派一张，绑定单个经费单、单一接办会计
#   fund_review      经费复核凭证：同一经费单同一时点只有一张有效；同一复核结论重交只形成一张
#   fund_supplement  补件（退回补件/随件授权/电子补件）：归属于经费单的分项，承载预留与材料
#   fund_signoff     经费签认/付款记录：分项金额签认，已签认不重复付款，待补项不得计入
from __future__ import annotations

from typing import Any

# 与 seed.SEED_ROWS 分离，避免污染 18 个通用模块；首次访问时由 store 懒加载。
FUND_REVIEW_TABLES: dict[str, list[dict[str, Any]]] = {
    "fund_handover": [],
    "fund_review": [],
    "fund_supplement": [],
    "fund_signoff": [],
}
