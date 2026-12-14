# The Owner's Findings

Read this when the owner states a finding of their own. Every finding the owner states is judged: the agents check it against the code for accuracy and against the agent's findings for conflicts. You only relay.

Send the finding, or several together, in the owner's own words to `pr-question-answerer` as a numbered owner-findings batch under the pause rule. Render after every reply that follows, and act on it:

- `PROPOSED` means the findings are written up as proposals. Run the findings judgement from `SKILL.md`.
- `DISCUSS` means a finding needs the owner before it can be written up, because it is unclear, changes the shape of the implementation, or cancels an agent finding only by shifting the trade-offs. Relay the answerer's questions to the owner as it wrote them and pass the owner's replies back under the pause rule, for as many turns as it takes. Never answer the questions yourself, even when you think you know the answer. When the answerer replies `PROPOSED`, run one judgement for the whole batch; when the owner withdrew the point, the answerer writes nothing for it.
- `OWNER FINDING REJECTED`, from `findings-judge`, means the judge found evidence against an owner finding. Show the owner that evidence and ask whether to keep or drop each rejected finding, then continue the judge with their choices under the pause rule. A kept finding appears with the objection under it. When the judge replies `JUDGED`, finish the judgement as `SKILL.md` says.

A dropped owner finding leaves no record anywhere, whether the judge rejected it or accepted it earlier: continue the judge with the owner's choice under the pause rule, and it removes the finding and its proposals itself. Write the drop to neither `packet.md` nor `review.json`.
