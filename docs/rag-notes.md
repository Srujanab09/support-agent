# RAG notes

Settings: TOP_K=4, MIN_SCORE=0.55, chat model qwen3:8b, temperature 0, embeddings nomic-embed-text

## Eval set (first entries, Dec 3)

| # | Question | Expected | Top hit (score) | Result | Verdict |
|---|----------|----------|-----------------|--------|---------|
| 1 | why firmware failure? | answer from fw-301 | fw-301 (0.709) | answered, cites [1] | correct |
| 2 | profile deployment job not stopped, stuck in idle | answer from job-202 / jobs-stuck-in-queue | job-202 (0.696), jobs-stuck-in-queue (0.673) | refused | likely FALSE REFUSAL: retrieval was right, the model was too strict |
| 3 | profile redeploy job failure | refuse (profiles not in docs) | dsc-102 (0.595) | refused | correct |
| 4 | what is the capital of france | refuse | none above 0.55 | refused before calling the LLM | correct |
| 5 | server unreachable after fw update | partial answer from dsc-101, or refuse | fw-301 (0.699), dsc-101 (0.578) | refused | acceptable, debatable |
| 6 | server unreachable | answer from dsc-101 | dsc-101 (0.584) | answered, cites [1], all 4 fix steps | correct |

## Observations
- The threshold only caught the clearly off-topic question (#4). Every support-style question had 2-4 hits above 0.55, so the prompt did the real refusal work.
- Scores depend on the query, not just relevance: the correct doc for #6 scored 0.584, but an irrelevant doc (dsc-102) scored 0.657 for #1. One global MIN_SCORE can't separate right from wrong. Next ideas: a reranker, or comparing the top score to the second instead of a fixed cutoff.
- Short queries score lower overall (#6: all 4 hits within 0.556-0.584), so the margin above the threshold is thin.
- #2 is the main bug: retrieval found the right docs, but generation refused, probably because "profile deployment" isn't in the docs. Try a prompt that allows a partial answer and says what's missing.
- Typos ("iddle") didn't hurt retrieval much; embeddings are fairly robust to them.
