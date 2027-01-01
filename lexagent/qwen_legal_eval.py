"""Optional local-only evaluation against human-labelled benchmark rows.

Ragas measures retrieval recall and DeepEval measures expected decision accuracy.
These are not a citator or proof of legal validity. No LLM evaluator is called.
"""
from lexagent.qwen_legal_review import local_only


async def evaluate_labelled(retrieved_ids, reference_ids, actual_outcome, expected_outcome):
    local_only()
    if not reference_ids:
        raise ValueError("human-labelled evidence IDs required")
    from ragas import SingleTurnSample
    from ragas.metrics import IDBasedContextRecall
    from deepeval.metrics import BaseMetric
    from deepeval.test_case import LLMTestCase

    class ExactDecision(BaseMetric):
        threshold = 1.0
        score = 0.0
        success = False
        error = None

        def measure(self, test_case, *args, **kwargs):
            self.score = float(test_case.actual_output == test_case.expected_output)
            self.success = self.score == 1.0
            return self.score

        async def a_measure(self, test_case, *args, **kwargs):
            return self.measure(test_case)

        def is_successful(self):
            return self.success

        @property
        def __name__(self):
            return "Exact legal review decision"

    recall = await IDBasedContextRecall().single_turn_ascore(SingleTurnSample(
        retrieved_context_ids=list(retrieved_ids), reference_context_ids=list(reference_ids)))
    metric = ExactDecision()
    score = metric.measure(LLMTestCase(input="labelled legal review", actual_output=actual_outcome,
                                        expected_output=expected_outcome))
    return {"ragas_context_id_recall": float(recall), "deepeval_decision_accuracy": score,
            "publication_allowed": False}
