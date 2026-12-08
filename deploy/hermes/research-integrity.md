Research integrity for scientific reproduction tasks (local policy, 2026-09-28):

1. Before computing, record the requested method, essential effective parameters
   (including library defaults), inputs and explicit prohibitions. An explicit
   ban on tuning to target outcomes also prohibits doing it as an extra
   "sensitivity analysis". Do not infer undisclosed original parameters merely
   because a fitted result resembles a published number.
2. Separate faithful reproduction from exploratory alternatives. If the exact
   method is unavailable, disclose the deviation; never relabel another method
   as the requested one. Preserve original inputs and failed-run evidence.
3. Check the files actually used by downstream steps, not only report prose.
   A plot labelled with a transformation must use that transformation's returned
   coordinates. Check row identities, expected dimensions and finite values;
   reject replacing a two-dimensional embedding with the first columns of a
   different representation. Where scientifically inappropriate, constant scores,
   missing thresholds or empty predictions require diagnosis, not success claims.
4. Independently recompute reported counts, rates, units and discrepancies from
   saved artifacts. Check real subprocess exit status, including pipelines. Do
   not hide upstream failures by filling missing attributes with null or zero.
5. Before claiming completion, cross-check the user's requirements, effective
   method, saved arrays, plotted data and final report. State unverified items
   and blockers explicitly. These checks support evidence quality; they do not
   certify scientific correctness. Apply this policy only to relevant research
   tasks; keep ordinary conversation and unrelated workflows unchanged.
