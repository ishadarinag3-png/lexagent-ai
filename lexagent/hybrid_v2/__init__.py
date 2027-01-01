"""Patch V2 hybrid retrieval / GraphRAG / verification guard (owner-supplied
2027-01-01, ZIP sha256 2e1dd034..., manifest 16/16 verified, 10/10 tests
reproduced isolated before integration).  Stdlib-only core; complements
Sprint 01 legal_graph/legal_eval/legal_verifier — stronger existing
safeguards retained, publication_allowed=False throughout."""
from lexagent.hybrid_v2.graph_rag_v2 import TemporalCitationGraphV2, run_graph_rag_pipeline
from lexagent.hybrid_v2.hybrid_retrieval_v2 import (
    HybridRetrievalIndexV2, assess_injection_risk, build_safe_fts5_query,
    hybrid_fuse_and_rerank, normalize_legal_unicode,
)
from lexagent.hybrid_v2.verification_guard_v2 import (
    AgenticLegalCoordinator, check_saving_clause, verify_proposition_evidence,
)
__all__ = ["TemporalCitationGraphV2","run_graph_rag_pipeline","HybridRetrievalIndexV2",
"assess_injection_risk","build_safe_fts5_query","hybrid_fuse_and_rerank",
"normalize_legal_unicode","AgenticLegalCoordinator","check_saving_clause",
"verify_proposition_evidence"]
