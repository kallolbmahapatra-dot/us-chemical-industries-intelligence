# Baseline Protocol

Before full LangGraph orchestration:
1. Freeze the 80-query evaluation set.
2. Select a representative issuer subset after catalogue preflight.
3. Build source-grounded gold answers for factual questions; policy golds already exist.
4. Compare at least three prompt strategies using the same model endpoint, context, retrieval evidence and decoding configuration:
   - P1: concise direct instruction + citations.
   - P2: structured role/task/constraints/output schema.
   - P3: evidence-first answer with explicit claim-evidence mapping and abstention threshold.
5. Run each query under controlled conditions and retain model ID, prompt version, retrieved sources, outputs, latency and token/cost data.
6. Score factual correctness, citation support, completeness, calculation accuracy, refusal behavior and abstention.
7. Record small-model failure taxonomy.
8. Do not claim results until actual endpoint runs are complete.
