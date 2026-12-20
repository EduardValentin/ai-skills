// The development workflow from an approved plan to a pull request, as a T3 Code workflow.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const { workflow, step, agent, ask, stop, title, pullRequests } = T3;

const AGENTS_DIR = process.env.AI_SKILLS_AGENTS ?? path.join(os.homedir(), ".claude/agents");
const LEDGER_DIR = path.join(os.homedir(), ".t3/ledger/development");

const REVIEWERS = ["security-reviewer", "performance-reviewer", "design-system-reviewer"];
const VERIFIERS = ["qa-verifier", "frontend-auditor"];
const ROLE_MODELS = {
  "security-reviewer": "claude-fable-5-2",
  "performance-reviewer": "claude-opus-5-5",
  "design-system-reviewer": "claude-sonnet-5-5",
  "qa-verifier": "claude-sonnet-5-5",
  "frontend-auditor": "claude-haiku-5-5",
  "branch-reviewer": "claude-fable-5-2",
  fixer: "claude-opus-5-5",
  "pull-request": "claude-sonnet-5-5",
};
const TIER_MODELS = {
  mechanical: "claude-sonnet-5-5",
  integration: "claude-opus-5-5",
  architecture: "claude-fable-5-2",
};
const TIERS = ["mechanical", "integration", "architecture"];
const BLOCKED_RETRIES = 3;
const CHECK_FIX_ROUNDS = 2;

const Payload = Schema.Struct({
  project: Schema.String,
  checkout: Schema.String,
  branch: Schema.String,
  base: Schema.String,
  spec: Schema.String,
  plan: Schema.String,
  reviews: Schema.Array(Schema.Literals(REVIEWERS)),
  rendered: Schema.Boolean,
  execution: Schema.optional(Schema.Literals(["native", "subagent-driven"])),
  startAtTask: Schema.optional(Schema.Number),
  model: Schema.optional(Schema.String),
  visualSpec: Schema.optional(Schema.String),
  integration: Schema.Literals(["pull request", "keep the branch", "ask"]),
  instanceId: Schema.optional(Schema.String),
  instructions: Schema.optional(Schema.String),
  branchReview: Schema.optional(
    Schema.Struct({
      instanceId: Schema.String,
      model: Schema.String,
      effort: Schema.optional(Schema.String),
    }),
  ),
});

const Finding = Schema.Struct({
  severity: Schema.Literals(["critical", "high", "medium", "low"]),
  title: Schema.String,
  detail: Schema.String,
  location: Schema.optional(Schema.String),
  needsOwner: Schema.Boolean,
});

const Report = Schema.Struct({
  verdict: Schema.Literals(["clean", "findings", "blocked"]),
  findings: Schema.Array(Finding),
  blocked: Schema.optional(Schema.String),
});

const Implemented = Schema.Struct({
  status: Schema.Literals(["done", "blocked"]),
  summary: Schema.String,
  blocked: Schema.optional(Schema.String),
});

const PlanTasks = Schema.Array(
  Schema.Struct({ number: Schema.Number, title: Schema.String, tier: Schema.String }),
);

const Recheck = Schema.Struct({
  findings: Schema.Array(
    Schema.Struct({
      id: Schema.String,
      status: Schema.Literals(["closed", "partly", "open"]),
      remains: Schema.optional(Schema.String),
    }),
  ),
});

const Rulings = Schema.Struct({
  rulings: Schema.Array(
    Schema.Struct({
      id: Schema.String,
      ruling: Schema.Literals(["fixed", "rejected", "needs-owner"]),
      reason: Schema.String,
      duplicateOf: Schema.optional(Schema.String),
    }),
  ),
});

const REPORT_RULES = `Do not write a report file. Submit your result as data instead:
- verdict "clean" with no findings, or "findings" with one entry per finding;
- verdict "blocked" with the reason in "blocked" when you cannot do the job, for example a missing input, a sign-in you cannot complete or an app that will not start. Say exactly what you need to go on;
- set needsOwner to true only when the fix depends on a decision that belongs to the owner.
Leave tooling faults out of the findings.`;

const APP_RULES = `Get a running app, a sign-in and test data the way the repository's own instructions say, and use nothing else. Stop and remove what you started before you submit your result. If the repository has no such instructions, or following them does not give you a working app, submit "blocked" and say what is missing.`;

const guard = (instead) =>
  `Do nothing hard to undo that the plan does not spell out: a data model change or migration, an API contract used outside the repository, deleting user data, or a side effect outside the checkout. Instead, ${instead}.`;

const VERIFIER_TASKS = {
  "qa-verifier": "Verify the work against the spec's acceptance criteria, in full.",
  "frontend-auditor":
    "Run the validators on what the diff adds or changes, and nothing else. Report one finding per distinct fault: the same rule on the same element is one finding across viewports and pages, and two rules are two findings.",
};

const wasChanged = (entry) =>
  entry.ruling === "fixed" || entry.owner === "change-code" || entry.owner === "instruct";

const BRANCH_REVIEWER = `You review a whole branch before it becomes a pull request. Read the spec and the plan, then the diff, and follow the changed code into the code it touches. Report correctness bugs, requirements the branch misses or gets wrong, and changes that leave the code harder to maintain than the repository's own conventions allow. Report only what you are confident is real, and say where it is. Change no file.`;

const withoutFrontmatter = (text) => text.replace(/^---\n[\s\S]*?\n---\n/, "").trim();

const planTasks = (text) => {
  const tasks = [];
  let fenced = false;
  for (const line of text.split("\n")) {
    if (line.startsWith("```")) fenced = !fenced;
    if (fenced) continue;
    const heading = line.match(/^### Task (\d+): (.+)$/);
    if (heading) tasks.push({ number: Number(heading[1]), title: heading[2].trim(), tier: "" });
    const tier = line.match(/^Tier: (\S+)$/);
    if (tier && tasks.length > 0 && !tasks.at(-1).tier) tasks.at(-1).tier = tier[1];
  }
  return tasks.map((task) => ({ ...task, tier: task.tier || "integration" }));
};

const modelFor = (payload, role, tier) => {
  if (role === "branch-reviewer" && payload.branchReview) {
    const { instanceId, model, effort } = payload.branchReview;
    return {
      model: {
        instanceId,
        model,
        ...(effort ? { options: [{ id: "reasoningEffort", value: effort }] } : {}),
      },
    };
  }
  if (!payload.instanceId) return {};
  const model = payload.model ?? (tier ? TIER_MODELS[tier] : ROLE_MODELS[role]);
  return { model: { instanceId: payload.instanceId, model } };
};

const workContext = (payload) =>
  `Checkout: ${payload.checkout}. Work only in this checkout: run every command there, not in the folder you start in.
Branch: ${payload.branch}, based on ${payload.base}. The diff is \`git diff ${payload.base}...HEAD\`.
Spec: ${payload.spec}
Plan: ${payload.plan}${payload.visualSpec ? `\nVisual spec: ${payload.visualSpec}` : ""}${payload.instructions ? `\n\nThe owner's instructions for this work: ${payload.instructions}` : ""}`;

const implementerBrief = (payload, task) =>
  `You implement ${task ? `one task of an approved plan: Task ${task.number}, "${task.title}". Do this task only` : "an approved plan, every task of it, in order"}.

${workContext(payload)}

Read the plan and the spec first. Then look at what the branch already holds, and do not redo work that is finished. Follow the plan's steps and the repository's instructions, run the checks ${task ? "the task names" : "each task names"}, and commit as the plan says. Add no attribution lines to commits.

${guard('submit "blocked" and say what needs the owner\'s decision')}

Submit "done" with one paragraph on what you did and what the checks showed, or "blocked" with the reason when you cannot go on.`;

const runImplementer = function* (payload, name, tier, task, choices) {
  let result = yield* agent(name, {
    project: payload.project,
    ...modelFor(payload, "implementer", tier),
    brief: implementerBrief(payload, task),
    returns: Implemented,
    timeout: "3 hours",
  });
  for (let attempt = 1; result.value.status === "blocked"; attempt++) {
    const reason = result.value.blocked ?? "no reason given";
    if (attempt > BLOCKED_RETRIES) {
      return { stopped: `${name} is still blocked: ${reason.slice(0, 200)}`, summary: reason, thread: result.thread };
    }
    const answer = yield* ask(`blocked-${name}-${attempt}`, {
      kind: "blocked",
      title: `${name} is blocked: ${reason.slice(0, 400)}`,
      choices,
      data: { step: name, blocked: reason },
    });
    const choice = Option.isNone(answer) ? "stop" : answer.value.choice;
    if (choice === "stop") {
      return { stopped: `${name} is blocked: ${reason.slice(0, 200)}`, summary: reason, thread: result.thread };
    }
    if (choice === "skip") return { skipped: true, summary: reason, thread: result.thread };
    result = yield* agent(`${name}-retry-${attempt}`, {
      thread: result.thread,
      brief: `The owner answered what blocked you: ${answer.value.reason ?? "try again"}\n\nGo on from where you stopped, and submit "done" or "blocked" as before.`,
      returns: Implemented,
      timeout: "3 hours",
    });
  }
  return { skipped: false, summary: result.value.summary, thread: result.thread };
};

const implement = function* (run, payload, tasks) {
  const retry = {
    value: "retry",
    description: "Try again; give what it needs in the reason",
    requireReason: true,
  };
  const end = { value: "stop", description: "End the run here" };
  const entry = (id, title, tier, outcome) => ({
    stage: "implement",
    id,
    title,
    tier,
    model: payload.model ?? TIER_MODELS[tier],
    status: outcome.stopped ? "blocked" : outcome.skipped ? "skipped" : "done",
    summary: outcome.summary,
  });

  if (payload.execution === "native") {
    const tier = tasks.length
      ? TIERS[Math.max(...tasks.map((task) => TIERS.indexOf(task.tier)))]
      : "integration";
    const outcome = yield* runImplementer(payload, "implement", tier, null, [retry, end]);
    const entries = [entry("plan", "The whole plan", tier, outcome)];
    yield* writeLedger("ledger-implement", run, payload, entries);
    if (outcome.stopped) return yield* stop(outcome.stopped);
    return { entries, thread: outcome.thread, skipped: [] };
  }

  const first = payload.startAtTask
    ? tasks.findIndex((task) => task.number === payload.startAtTask)
    : 0;
  const entries = [];
  const skipped = [];
  for (const task of tasks.slice(first)) {
    const outcome = yield* runImplementer(payload, `implement-task-${task.number}`, task.tier, task, [
      retry,
      { value: "skip", description: "Go on without this task" },
      end,
    ]);
    entries.push(entry(`task-${task.number}`, task.title, task.tier, outcome));
    yield* writeLedger(`ledger-implement-${task.number}`, run, payload, entries);
    if (outcome.stopped) return yield* stop(outcome.stopped);
    if (outcome.skipped) skipped.push(`Task ${task.number}: ${task.title}`);
  }
  return { entries, thread: undefined, skipped };
};

const describe = (findings) =>
  findings
    .map(
      (f) =>
        `- ${f.id} (${f.severity}, from ${f.role})${f.location ? ` at ${f.location}` : ""}: ${f.title}\n  ${f.detail}${f.ownerRuling ? `\n  The owner's ruling: ${f.ownerRuling}` : ""}`,
    )
    .join("\n");

const inspect = function* (payload, roles, role, task) {
  let result = yield* agent(role, {
    project: payload.project,
    ...modelFor(payload, role),
    brief: `${role === "branch-reviewer" ? BRANCH_REVIEWER : roles[role]}\n\n## This run\n\n${workContext(payload)}\n\n${task}\n\n${REPORT_RULES}`,
    returns: Report,
    timeout: "2 hours",
  });

  for (let attempt = 1; result.value.verdict === "blocked" && attempt <= BLOCKED_RETRIES; attempt++) {
    const reason = result.value.blocked ?? "no reason given";
    const answer = yield* ask(`blocked-${role}-${attempt}`, {
      kind: "blocked",
      title: `${role} is blocked: ${reason.slice(0, 400)}`,
      choices: [
        {
          value: "retry",
          description: "Try again; give what it needs in the reason",
          requireReason: true,
        },
        { value: "skip", description: "Go on without this stage" },
        { value: "stop", description: "End the run here" },
      ],
      data: { role, blocked: reason },
    });
    const choice = Option.isNone(answer) ? "skip" : answer.value.choice;
    if (choice === "stop") return yield* stop(`${role} is blocked: ${reason.slice(0, 200)}`);
    if (choice === "skip") break;
    result = yield* agent(`${role}-retry-${attempt}`, {
      thread: result.thread,
      brief: `The owner answered what blocked you: ${answer.value.reason ?? "try again"}\n\nDo the job again from where you stopped.\n\n${REPORT_RULES}`,
      returns: Report,
      timeout: "2 hours",
    });
  }
  return result;
};

const collect = (stage, role, result) =>
  result.value.findings.map((finding, index) => ({
    ...finding,
    id: `${role}-${index + 1}`,
    stage,
    role,
    thread: result.thread,
  }));

const fixRound = function* (payload, stage, findings, fixer) {
  if (findings.length === 0) return { entries: [], fixer };

  const fixed = yield* agent(`fix-${stage}`, {
    ...(fixer ? { thread: fixer } : { project: payload.project, ...modelFor(payload, "fixer") }),
    brief: `Fix the findings below on the branch, in the checkout, and commit each fix. Follow the repository's instructions and add no attribution lines to commits. ${guard('give that finding the ruling "needs-owner"')}

${workContext(payload)}

For every finding, return one ruling under its id: "fixed" when you fixed it, "rejected" when the finding is wrong or the fix would make the code worse, and "needs-owner" when it depends on a decision that belongs to the owner. Give the reason in one or two plain sentences. When two findings describe the same problem, fix it once, and give the later one "duplicateOf" with the first one's id and the same ruling.

${describe(findings)}`,
    returns: Rulings,
    timeout: "3 hours",
  });

  const byId = new Map(fixed.value.rulings.map((r) => [r.id, r]));
  const entries = [];
  const ordered = [];
  for (const finding of findings) {
    const ruling = byId.get(finding.id) ?? { ruling: "needs-owner", reason: "The fixer gave no ruling." };
    const duplicateOf = ruling.duplicateOf && byId.has(ruling.duplicateOf) ? ruling.duplicateOf : null;
    let owner = null;
    let ownerReason = null;
    if (ruling.ruling !== "fixed" && !duplicateOf) {
      const answer = yield* ask(`rule-${stage}-${finding.id}`, {
        kind: "ruling",
        title: `${finding.title} (${finding.severity}, ${finding.role}). Fixer: ${ruling.ruling}. ${ruling.reason}`,
        choices: [
          { value: "change-code", description: "Fix it in the code, as the finding describes" },
          {
            value: "instruct",
            description: "Handle it another way; say how in the reason",
            requireReason: true,
          },
          { value: "dismiss", description: "Not a problem; nothing changes" },
          { value: "defer", description: "Real, but leave it open for later" },
        ],
        data: finding,
      });
      owner = Option.isNone(answer) ? "defer" : answer.value.choice;
      ownerReason = Option.isNone(answer) ? null : (answer.value.reason ?? null);
      if (owner === "change-code" || owner === "instruct") {
        ordered.push({
          ...finding,
          ownerRuling:
            owner === "change-code"
              ? `fix it in the code as the finding describes${ownerReason ? `. ${ownerReason}` : ""}`
              : ownerReason,
        });
      }
    }
    entries.push({
      ...finding,
      ruling: ruling.ruling,
      reason: ruling.reason,
      duplicateOf,
      owner,
      ownerReason,
    });
  }

  if (ordered.length > 0) {
    yield* agent(`fix-${stage}-ordered`, {
      thread: fixed.thread,
      brief: `The owner ruled on these findings. Do what each ruling says, and commit what you change.\n\n${describe(ordered)}`,
      timeout: "2 hours",
    });
  }
  return { entries, fixer: fixed.thread };
};

const writeLedger = (name, run, payload, entries) =>
  step(
    name,
    { returns: Schema.String },
    Effect.sync(() => {
      fs.mkdirSync(LEDGER_DIR, { recursive: true });
      const file = path.join(LEDGER_DIR, `${run.id}.jsonl`);
      const at = new Date().toISOString();
      const lines = entries.map((entry) =>
        JSON.stringify({ run: run.id, at, project: payload.project, branch: payload.branch, ...entry }),
      );
      fs.writeFileSync(file, lines.join("\n") + (lines.length ? "\n" : ""));
      return file;
    }),
  );

workflow(
  "development",
  {
    version: 1,
    payload: Payload,
    asks: {
      ruling: "Rule on a finding",
      blocked: "Unblock a stage",
      integration: "Choose how the branch is integrated",
    },
  },
  Effect.fn(function* (request, run) {
    yield* title(`${request.execution ? "Development" : "After implementation"}: ${request.branch}`);

    const roles = yield* step(
      "roles",
      { returns: Schema.Record(Schema.String, Schema.String) },
      Effect.sync(() =>
        Object.fromEntries(
          [...REVIEWERS, ...VERIFIERS].map((role) => [
            role,
            withoutFrontmatter(fs.readFileSync(path.join(AGENTS_DIR, `${role}.md`), "utf8")),
          ]),
        ),
      ),
    );

    let payload = request;
    let built = { entries: [], thread: undefined, skipped: [] };
    if (request.execution) {
      const tasks = yield* step(
        "plan-tasks",
        { returns: PlanTasks },
        Effect.sync(() => planTasks(fs.readFileSync(request.plan, "utf8"))),
      );
      const unknown = tasks.find((task) => !TIERS.includes(task.tier));
      if (unknown) {
        return yield* stop(
          `Task ${unknown.number} in ${request.plan} has the tier "${unknown.tier}". Use ${TIERS.join(", ")}.`,
        );
      }
      if (request.execution === "subagent-driven") {
        if (tasks.length === 0) {
          return yield* stop(
            `No task found in ${request.plan}. Each task needs a heading "### Task <n>: <title>".`,
          );
        }
        if (request.startAtTask && !tasks.some((task) => task.number === request.startAtTask)) {
          return yield* stop(`${request.plan} has no Task ${request.startAtTask} to start at.`);
        }
      }
      built = yield* implement(run, request, tasks);
      if (built.skipped.length > 0) {
        const note = `These plan tasks were skipped on the owner's decision: ${built.skipped.join("; ")}. Do not implement them and do not report their absence.`;
        payload = {
          ...request,
          instructions: request.instructions ? `${request.instructions}\n\n${note}` : note,
        };
      }
    }

    const reviewers = [
      ...(payload.branchReview || payload.execution ? ["branch-reviewer"] : []),
      ...payload.reviews,
    ];
    const reviews = reviewers.length
      ? yield* Effect.all(
          reviewers.map((role) =>
            Effect.gen(function* () {
              return yield* inspect(
                payload,
                roles,
                role,
                role === "design-system-reviewer" && payload.visualSpec
                  ? `Review the whole branch. Visual spec: ${payload.visualSpec}`
                  : "Review the whole branch.",
              );
            }),
          ),
          { concurrency: reviewers.length },
        )
      : [];
    const reviewFindings = reviews.flatMap((result, index) =>
      collect("review", reviewers[index], result),
    );
    const reviewed = yield* fixRound(payload, "review", reviewFindings, built.thread);
    yield* writeLedger("ledger-review", run, payload, [...built.entries, ...reviewed.entries]);

    const verifiers = payload.rendered ? VERIFIERS : ["qa-verifier"];
    const verified = [];
    for (const role of verifiers) {
      verified.push(
        yield* inspect(
          payload,
          roles,
          role,
          `${VERIFIER_TASKS[role]}\n\n${APP_RULES}`,
        ),
      );
    }
    const verifyFindings = verified.flatMap((result, index) =>
      collect("verify", verifiers[index], result),
    );
    const repaired = yield* fixRound(payload, "verify", verifyFindings, reviewed.fixer);

    const rechecked = new Map();
    for (const [index, role] of verifiers.entries()) {
      const mine = repaired.entries.filter((entry) => entry.role === role && wasChanged(entry));
      if (mine.length === 0) continue;
      const recheck = yield* agent(`recheck-${role}`, {
        thread: verified[index].thread,
        brief: `The findings below were fixed and the fixes are committed on the branch. Check each one again against the running app. Return every one under its id: "closed" when nothing of it is left, "partly" when the fault it named is gone but something of it is left, and "open" when it is unchanged. For "partly" and "open", say in "remains" what is left, in one sentence.\n\n${describe(mine)}\n\n${APP_RULES}`,
        returns: Recheck,
        timeout: "2 hours",
      });
      const byId = new Map(recheck.value.findings.map((finding) => [finding.id, finding]));
      for (const entry of mine) {
        rechecked.set(entry.id, byId.get(entry.id) ?? { status: "open", remains: "The recheck did not report on it." });
      }
    }
    const verifyEntries = repaired.entries.map((entry) => ({
      ...entry,
      recheck: rechecked.get(entry.id)?.status ?? null,
      remains: rechecked.get(entry.id)?.remains ?? null,
    }));
    const entries = [...reviewed.entries, ...verifyEntries];
    const ledger = yield* writeLedger("ledger-verify", run, payload, [...built.entries, ...entries]);

    const distinct = entries.filter((entry) => !entry.duplicateOf);
    const stages = [...reviewers, ...verifiers];
    const summary = {
      ledger,
      implemented: built.entries.filter((entry) => entry.status === "done").length,
      skippedTasks: built.skipped,
      findings: distinct.length,
      duplicates: entries.length - distinct.length,
      fixed: distinct.filter((entry) => wasChanged(entry) && (entry.recheck ?? "closed") === "closed").length,
      partly: distinct
        .filter((entry) => entry.recheck === "partly")
        .map((entry) => `${entry.title}: ${entry.remains ?? "no detail given"}`),
      dismissed: distinct.filter((entry) => entry.owner === "dismiss").length,
      open: distinct.filter((entry) => entry.owner === "defer" || entry.recheck === "open").length,
      skipped: [...reviews, ...verified]
        .map((result, index) => ({ stage: stages[index], result }))
        .filter(({ result }) => result.value.verdict === "blocked")
        .map(({ stage, result }) => `${stage}: ${result.value.blocked ?? "no reason given"}`),
    };
    let integration = payload.integration;
    if (integration === "ask") {
      const answer = yield* ask("integration", {
        kind: "integration",
        title: `The work on ${payload.branch} is verified. How should it be integrated?`,
        choices: [
          { value: "pull-request", description: "Push the branch and open a pull request" },
          { value: "keep", description: "Leave the branch as it is" },
        ],
        data: summary,
      });
      integration =
        !Option.isNone(answer) && answer.value.choice === "pull-request"
          ? "pull request"
          : "keep the branch";
    }
    if (integration !== "pull request") return summary;

    const opened = yield* agent("pull-request", {
      project: payload.project,
      ...modelFor(payload, "pull-request"),
      brief: `Push the branch ${payload.branch} and open a pull request against ${payload.base}, following the repository's instructions. Add no attribution lines to the commits or the description. Do not merge it.\n\n${workContext(payload)}`,
      returns: Schema.Struct({ url: Schema.String }),
      timeout: "30 minutes",
    });
    const pullRequest = { project: payload.project, url: opened.value.url };
    const settled = { until: "checks", timeout: "2 hours" };
    let standing = yield* pullRequests.wait("checks", pullRequest, settled);
    let checkFixer = repaired.fixer;
    let checkFixRounds = 0;
    while (
      !Option.isNone(standing) &&
      standing.value.state === "open" &&
      standing.value.checks === "failing" &&
      checkFixRounds < CHECK_FIX_ROUNDS
    ) {
      checkFixRounds++;
      const fixed = yield* agent(`fix-checks-${checkFixRounds}`, {
        ...(checkFixer
          ? { thread: checkFixer }
          : { project: payload.project, ...modelFor(payload, "fixer") }),
        brief: `The checks on the pull request ${opened.value.url} are failing. Read the failing checks with the repository's own tools, fix them on the branch, commit and push, and end your turn only once the checks have started on the new commit. Add no attribution lines. ${guard("leave it and say so in your reply")}\n\n${workContext(payload)}`,
        timeout: "2 hours",
      });
      checkFixer = fixed.thread;
      standing = yield* pullRequests.wait(`checks-${checkFixRounds}`, pullRequest, settled);
    }
    return {
      ...summary,
      pullRequest: opened.value.url,
      checks: Option.isNone(standing) ? "timed out" : standing.value.checks,
      checkFixRounds,
    };
  }),
);
