# Fixed business obligations — draft increment

The active SQL engine now stops before schema selection or SQL generation when bounded structured requirements extraction fails. For enabled semantic requirements, candidate SQL must satisfy the initially extracted obligations and explicit projection count. Failed deterministic proof triggers bounded SQL correction, not candidate-dependent contract replacement. Independent SQL review may reject an interpretation, but even an affirmative verdict carrying a replacement contract cannot authorize execution. The engine checks the initial requirements digest against both the model-facing payload and typed obligations before executing SQL. Successful semantic-contract evidence retains matching initial and final digests.

This removes the candidate-driven reconciliation path from the active engine, not the historical compatibility helpers or their unit tests. Existing authorization, row-scope, SQL AST, hard semantic rules, result checks and compact confirmed-metric paths remain. The existing semantic-requirements feature switch is not changed.

Three engine regression tests were added to the existing offline retry-policy suite: invalid extraction stops before generation; wrong projection is retried without changing obligations; affirmative review proposing a replacement cannot execute.

Tradeoff: valid SQL may now be rejected if the initial interpreter was wrong or the deterministic checker cannot prove a complex obligation. Future work must implement candidate-blind intent revalidation and explicit versioned replanning (or focused clarification), without weakening authorization or accepting SQL under a silently revised contract. This increment does not independently prove the extracted intent, remove all free-text constraints, or provide complete generic predicate equivalence.

Local repository clone was unavailable (DNS/network); full regression and actual database/provider acceptance require verified CI or an authorized runtime. No measured live accuracy is claimed. Keep PR #14 in draft and do not merge until release gates pass.
