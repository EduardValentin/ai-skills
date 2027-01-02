// The development workflow from an approved plan to a pull request, as a T3 Code workflow.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { Worker } from "node:worker_threads";

const { workflow, step, agent, ask, stop, title, pullRequests } = T3;

const INSTALLATION = "__AI_SKILLS_INSTALLATION__";
const CONTINUE = "\nTo continue, start a new run under a new key";
const LEDGER_DIR = path.join(os.homedir(), ".t3/ledger/development");
const screenshotsDir = (run) => path.join(LEDGER_DIR, `${run.id}-screenshots`);

const REVIEWERS = ["security-reviewer", "performance-reviewer", "design-system-reviewer"];
const VERIFIERS = ["qa-verifier", "frontend-auditor"];
const ROLE_MODELS = {
  "security-reviewer": { model: "fable", effort: "high" },
  "performance-reviewer": { model: "opus", effort: "high" },
  "design-system-reviewer": { model: "sonnet", effort: "medium" },
  "qa-verifier": { model: "sonnet", effort: "medium" },
  "frontend-auditor": { model: "haiku", effort: "medium" },
  "branch-reviewer": { model: "fable", effort: "high" },
  fixer: { model: "opus", effort: "medium" },
  "pull-request": { model: "sonnet", effort: "medium" },
};
const TIER_MODELS = {
  mechanical: { model: "sonnet", effort: "medium" },
  integration: { model: "opus", effort: "medium" },
  architecture: { model: "fable", effort: "high" },
};
const CODEX_WORKFLOW_MODELS = {
  mechanical: { model: "luna", effort: "medium" },
  integration: { model: "sol", effort: "medium" },
  architecture: { model: "astra", effort: "high" },
  "branch-reviewer": { model: "astra", effort: "high" },
  fixer: { model: "sol", effort: "medium" },
  "pull-request": { model: "luna", effort: "medium" },
};
const TIERS = ["mechanical", "integration", "architecture"];
const BLOCKED_RETRIES = 3;
const CHECK_FIX_ROUNDS = 2;
const TASK_FIX_ROUNDS = 5;
const RESUMED_FIX_ROUNDS = 3;
const TEMPLATES = {
  implementer: [
    "subagent-driven-development/implementer-prompt.md",
    [
      "Task N: [task name]",
      "[BRIEF_FILE]",
      "[Scene-setting: where this fits, dependencies, architectural context]",
      "[directory]",
      "[REPORT_FILE]",
    ],
  ],
  taskReviewer: [
    "subagent-driven-development/task-reviewer-prompt.md",
    ["[BRIEF_FILE]", "[GLOBAL_CONSTRAINTS]", "[REPORT_FILE]", "[BASE_SHA]", "[HEAD_SHA]", "[DIFF_FILE]"],
  ],
  reReviewer: [
    "subagent-driven-development/re-review-prompt.md",
    ["[BRIEF_FILE]", "[FINDINGS]", "[REPORT_FILE]", "[FIX_BASE_SHA]", "[HEAD_SHA]", "[DIFF_FILE]"],
  ],
  codeReviewer: [
    "requesting-code-review/code-reviewer.md",
    ["[DESCRIPTION]", "[PLAN_OR_REQUIREMENTS]", "[BASE_SHA]", "[HEAD_SHA]"],
  ],
};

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
  superpowers: Schema.String,
  model: Schema.optional(Schema.String),
  visualSpec: Schema.optional(Schema.String),
  designReference: Schema.optional(Schema.String),
  designerReview: Schema.optional(Schema.Boolean),
  integration: Schema.optional(Schema.Literals(["pull request", "keep the branch"])),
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

const Screenshot = Schema.Struct({ file: Schema.String, caption: Schema.String });

const Report = Schema.Struct({
  verdict: Schema.Literals(["clean", "findings", "blocked"]),
  findings: Schema.Array(Finding),
  blocked: Schema.optional(Schema.String),
  screenshots: Schema.optional(Schema.Array(Screenshot)),
});

const Implemented = Schema.Struct({
  status: Schema.Literals(["done", "blocked"]),
  summary: Schema.String,
  blocked: Schema.optional(Schema.String),
});

const TaskFinding = Schema.Struct({
  severity: Schema.Literals(["critical", "important", "minor"]),
  title: Schema.String,
  detail: Schema.String,
  location: Schema.optional(Schema.String),
  planMandated: Schema.Boolean,
});

const TaskReview = Schema.Struct({
  findings: Schema.Array(TaskFinding),
  cannotVerify: Schema.Array(Schema.String),
});

const ReReview = Schema.Struct({
  open: Schema.Array(Schema.String),
  breakage: Schema.Array(TaskFinding),
  outOfScope: Schema.Array(Schema.String),
});

const Facts = Schema.Record(Schema.String, Schema.String);

const PlanTasks = Schema.Array(
  Schema.Struct({ number: Schema.Number, title: Schema.String, tier: Schema.String }),
);

const RecheckFindings = Schema.Array(
  Schema.Struct({
    id: Schema.String,
    status: Schema.Literals(["closed", "partly", "open"]),
    remains: Schema.optional(Schema.String),
  }),
);

const Recheck = Schema.Struct({
  findings: RecheckFindings,
  screenshots: Schema.optional(Schema.Array(Screenshot)),
});

const ReviewRecheck = Schema.Struct({
  findings: RecheckFindings,
  breakage: Schema.Array(TaskFinding),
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

const APP_RULES = `Start your own app and sign in the way the repository's own instructions say, never another way. Creating the accounts and data the work needs in that app is part of your job: reuse the repository's fixtures and test helpers, however long the setup. Stop and remove what you started and created before you submit your result. Submit "blocked" only when the repository does not say how to start the app or sign in, or when you tried and it failed, and say what you tried.`;

const guard = (instead) =>
  `Do nothing hard to undo that the plan does not spell out: a data model change or migration, an API contract used outside the repository, deleting user data, or a side effect outside the checkout. Instead, ${instead}.`;

const VERIFIER_TASKS = {
  "qa-verifier": "Verify the work against the spec's acceptance criteria, in full.",
  "frontend-auditor":
    "Run the validators on what the diff adds or changes, and nothing else. Report one finding per distinct fault: the same rule on the same element is one finding across viewports and pages, and two rules are two findings.",
};

const screenshotRules = (dir) =>
  `Save one screenshot for each criterion that passed and is visible in the interface, with the tested element highlighted, as a PNG in ${dir}, creating that folder first. Give each file a different name. List each one in "screenshots", with its absolute path as "file" and one sentence on what it shows as "caption". Leave out criteria that failed.`;

const RETAKE_RULES = `Where a fix changed what one of your screenshots shows, take it again under the same file name, and take one for each criterion that passes now and has none. Return in "screenshots" the full list for the pull request.`;

const shown = (screenshots) => {
  const names = new Set();
  return screenshots.filter(({ file }) => {
    const name = path.basename(file);
    if (!/\.png$/i.test(name) || names.has(name) || !fs.existsSync(file)) return false;
    names.add(name);
    return true;
  });
};

const acts = (owner) => owner === "change-code" || owner === "instruct";

const wasChanged = (entry) => entry.ruling === "fixed" || acts(entry.owner);

const promptOf = (file) => {
  const fenced = fs.readFileSync(file, "utf8").match(/^```\n([\s\S]*?)\n```$/m)?.[1] ?? "";
  const lines = fenced.split("\n");
  const start = lines.findIndex((line) => line.trim() === "prompt: |");
  if (start < 0) throw new Error(`${file} has no prompt block`);
  return lines
    .slice(start + 1)
    .map((line) => line.replace(/^ {4}/, ""))
    .join("\n")
    .trim();
};

const SCRIPTS = ["sdd-workspace", "task-brief", "review-package"];

const templates = (skills) => {
  const absent = SCRIPTS.filter(
    (script) => !fs.existsSync(path.join(skills, "subagent-driven-development/scripts", script)),
  );
  if (absent.length > 0) {
    throw new Error(`${skills} has no ${absent.join(", ")} script; this workflow was written against superpowers 7.0.2`);
  }
  return Object.fromEntries(
    Object.entries(TEMPLATES).map(([name, [file, placeholders]]) => {
      const text = promptOf(path.join(skills, file));
      const missing = placeholders.filter((placeholder) => !text.includes(placeholder));
      if (missing.length > 0) {
        throw new Error(`${file} no longer has ${missing.join(", ")}; this workflow was written against superpowers 7.0.2`);
      }
      return [name, text];
    }),
  );
};

const fill = (text, values) =>
  Object.entries(values).reduce((out, [key, value]) => out.split(key).join(value), text);

const git = (payload, ...args) =>
  execFileSync("git", ["-C", payload.checkout, ...args], { encoding: "utf8" }).trim();

const sdd = (payload, script, ...args) =>
  execFileSync(
    "bash",
    [path.join(payload.superpowers, "subagent-driven-development/scripts", script), "-C", payload.checkout, ...args],
    { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] },
  ).trim();

const reviewPackage = (payload, base) => {
  const head = git(payload, "rev-parse", "HEAD");
  if (head === base) return { base, head, diff: "" };
  const diff = sdd(payload, "review-package", payload.plan, base, head).match(/^wrote (.+): \d+ commit/m)?.[1];
  if (!diff) throw new Error("review-package printed no file path");
  return { base, head, diff };
};

const facts = function* (name, read) {
  const result = yield* step(
    name,
    { returns: Facts },
    Effect.sync(() => {
      try {
        return read();
      } catch (error) {
        return { error: String(error.stderr || error.message).trim().slice(0, 400) };
      }
    }),
  );
  if (result.error) return yield* stop(`${name} failed: ${result.error}`);
  return result;
};

const verifiersFor = (payload) => {
  if (!payload.rendered) return ["qa-verifier"];
  return payload.designerReview ? [...VERIFIERS, "frontend-designer"] : VERIFIERS;
};

const resolverArgs = (payload) => {
  const args = [...INSTALLATION.args, "development", payload.project, payload.checkout];
  if (payload.instanceId) args.push(`--instance=${payload.instanceId}`);
  if (payload.model !== undefined) args.push(`--model=${payload.model}`);
  if (payload.model === undefined) {
    const families = new Set(Object.values(CODEX_WORKFLOW_MODELS).map(({ model }) => model));
    for (const family of families) args.push(`--codex-family=${family}`);
  }
  if (payload.branchReview) {
    const { instanceId, model, effort } = payload.branchReview;
    args.push(`--branch-review-instance=${instanceId}`, `--branch-review-model=${model}`);
    if (effort !== undefined) args.push(`--branch-review-effort=${effort}`);
  }
  const roles = new Set([...payload.reviews, ...verifiersFor(payload)]);
  for (const role of roles) args.push(`--role=${role}`);
  return args;
};

const selectedRolePrompts = async (payload) => {
  if (typeof INSTALLATION === "string") {
    return { error: "Install this workflow with scripts/sync t3 before starting a new run." };
  }
  const { python, connection } = INSTALLATION;
  const workerData = { python, args: resolverArgs(payload), cwd: os.homedir(), connection };
  // The resolver calls this T3 server over MCP, so its synchronous subprocess must run off the server thread.
  return new Promise((resolve) => {
    try {
      const worker = new Worker(`
        const { parentPort, workerData } = require("node:worker_threads");
        const { execFileSync } = require("node:child_process");
        const { python, args, cwd, connection } = workerData;
        try {
          const output = execFileSync(python, args, {
            cwd,
            env: { ...process.env, ...(connection ? { AI_SKILLS_T3_CONNECTION: connection } : {}) },
            encoding: "utf8",
            stdio: ["ignore", "pipe", "pipe"],
            timeout: 45_000,
          });
          parentPort.postMessage(JSON.parse(output));
        } catch (error) {
          parentPort.postMessage({ error: String(error.stderr || "Workspace resolver failed.").trim().slice(0, 400) });
        }
      `, { eval: true, workerData });
      worker.once("message", resolve);
      worker.once("error", () => resolve({ error: "Workspace resolver worker failed." }));
      worker.once("exit", () => resolve({ error: "Workspace resolver worker exited without a result." }));
    } catch {
      resolve({ error: "Could not start the workspace resolver worker." });
    }
  });
};

const agentProject = (payload) => ({
  project: payload.project,
  ...(payload.worktree && { workspace: { type: "existing_worktree", worktreePath: payload.worktree } }),
});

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

const defaultModel = (driver, role, tier) => {
  if (driver === "codex") return CODEX_WORKFLOW_MODELS[tier ?? role];
  return tier ? TIER_MODELS[tier] : ROLE_MODELS[role];
};

const modelFor = (payload, role, tier) => {
  if (payload.managed) {
    if (payload.roleModels[role]) return { model: payload.roleModels[role] };
    if (payload.roleModels.workflowOverride) return { model: payload.roleModels.workflowOverride };
    const { model: name, effort } = defaultModel(payload.driver, role, tier);
    const model = payload.codexFamilies?.[name] ?? name;
    const id = payload.driver === "codex" ? "reasoningEffort" : "effort";
    return { model: { instanceId: payload.instanceId, model, options: [{ id, value: effort }] } };
  }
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
  if (payload.model) return { model: { instanceId: payload.instanceId, model: payload.model } };
  const { model, effort } = tier ? TIER_MODELS[tier] : ROLE_MODELS[role];
  return { model: { instanceId: payload.instanceId, model, options: [{ id: "effort", value: effort }] } };
};

const shouldPublish = (payload) => payload.managed
  ? payload.integration === "pull request"
  : payload.integration !== "keep the branch";

const decided = (payload) =>
  payload.answers.length > 0
    ? `\n\nThe owner decided these during this run, and they stand beside the spec:\n${payload.answers.map((line) => `- ${line}`).join("\n")}`
    : "";

const workContext = (payload) =>
  `Checkout: ${payload.checkout}. Work only in this checkout: run every command there, not in the folder you start in.
Branch: ${payload.branch}, based on ${payload.base}. The diff is \`git diff ${payload.base}...HEAD\`.
Spec: ${payload.spec}
Plan: ${payload.plan}${payload.designReference ? `\nDesign reference: ${payload.designReference}` : ""}${payload.visualSpec ? `\nVisual spec: ${payload.visualSpec}` : ""}${payload.instructions ? `\n\nThe owner's instructions for this work: ${payload.instructions}` : ""}${decided(payload)}`;

const IMPLEMENTED_RULES = `Your reply is data: submit "done" with the short report as "summary", concerns included, or "blocked" with the specifics in "blocked" where you would report BLOCKED or NEEDS_CONTEXT. Nobody answers a question mid-task here, so a question you need answered is "blocked".`;

const contract = (payload) =>
  `## This run

${workContext(payload)}

${guard('submit "blocked" and say what needs the owner\'s decision')} Add no attribution lines to commits.

${IMPLEMENTED_RULES}`;

const nativeBrief = (payload) =>
  `Load the skill superpowers:executing-plans and follow it for this plan, with two changes: do not run its final whole-branch review, and do not use superpowers:finishing-a-development-branch. This workflow does both after you. Look first at what the branch already holds, and do not redo finished work. If you cannot load the skill, submit "blocked".

${contract(payload)} End the summary with every "Ruling:" line from your ledger.`;

const taskBrief = (payload, prompts, task, files) =>
  `${fill(prompts.implementer, {
    "Task N: [task name]": `Task ${task.number}: ${task.title}`,
    "[BRIEF_FILE]": files.brief,
    "[Scene-setting: where this fits, dependencies, architectural context]": `Earlier tasks are committed on the branch; \`git log ${payload.base}..HEAD\` shows what they built.`,
    "[directory]": payload.checkout,
    "[REPORT_FILE]": files.report,
  })}

${contract(payload)}`;

const CHOICES = {
  retry: { value: "retry", description: "Try again; give what it needs in the reason", requireReason: true },
  stop: { value: "stop", description: "End the run here" },
};

const unblock = function* (payload, name, first, { blocked, choices, retry }) {
  let result = first;
  for (let attempt = 1; blocked(result.value); attempt++) {
    const reason = result.value.blocked ?? "no reason given";
    if (attempt > BLOCKED_RETRIES) {
      return { result, reason, ended: `${name} is still blocked: ${reason.slice(0, 200)}` };
    }
    const answer = yield* ask(`blocked-${name}-${attempt}`, {
      kind: "blocked",
      title: `${name} is blocked: ${reason.slice(0, 400)}`,
      choices,
      data: { step: name, blocked: reason },
    });
    const choice = Option.isNone(answer) ? "stop" : answer.value.choice;
    if (choice === "stop") return { result, reason, ended: `${name} is blocked: ${reason.slice(0, 200)}` };
    if (choice === "skip") return { result, reason, skipped: true };
    if (answer.value.reason) payload.answers.push(`Asked by ${name}: ${reason.slice(0, 300)} Answer: ${answer.value.reason}`);
    result = yield* agent(`${name}-retry-${attempt}`, {
      thread: result.thread,
      brief: `The owner answered what blocked you: ${answer.value.reason ?? "try again"}\n\nGo on from where you stopped, and submit your result as before.`,
      ...retry,
    });
  }
  return { result };
};

const runImplementer = function* (payload, name, tier, brief, choices) {
  const first = yield* agent(name, {
    ...agentProject(payload),
    ...modelFor(payload, "implementer", tier),
    brief,
    returns: Implemented,
    timeout: "3 hours",
  });
  const { result, reason, ended, skipped } = yield* unblock(payload, name, first, {
    blocked: (value) => value.status === "blocked",
    choices,
    retry: { returns: Implemented, timeout: "3 hours" },
  });
  if (ended) return { stopped: ended, summary: reason, thread: result.thread };
  if (skipped) return { skipped: true, summary: reason, thread: result.thread };
  return { skipped: false, summary: result.value.summary, thread: result.thread };
};

const told = (finding) =>
  `${finding.title}${finding.location ? ` (${finding.location})` : ""}: ${finding.detail}${finding.planMandated ? " The plan asks for this, and the spec is binding: fix it to the spec." : ""}`;

const reviewTask = function* (payload, prompts, task, files, implementer) {
  const n = task.number;
  const outcome = { fixRounds: 0, parked: [], minors: [], cannotVerify: [] };
  let range = yield* facts(`package-${n}`, () => reviewPackage(payload, files.base));
  if (!range.diff) {
    const nudged = yield* agent(`commit-task-${n}`, {
      thread: implementer,
      brief: `You reported Task ${n} done, but the branch has no new commit. Commit your work now, or submit "blocked" and say why the task needed no change.`,
      returns: Implemented,
      timeout: "30 minutes",
    });
    range = yield* facts(`package-${n}-again`, () => reviewPackage(payload, files.base));
    if (!range.diff) {
      outcome.parked.push(`Task ${n} committed nothing: ${(nudged.value.blocked ?? nudged.value.summary).slice(0, 300)}`);
      return outcome;
    }
  }

  const review = yield* agent(`review-task-${n}`, {
    ...agentProject(payload),
    ...modelFor(payload, "task-reviewer", task.tier),
    brief: `${fill(prompts.taskReviewer, {
      "[BRIEF_FILE]": files.brief,
      "[GLOBAL_CONSTRAINTS]": `The "Global Constraints" section of ${payload.plan}, when it has one, and the spec ${payload.spec}.`,
      "[REPORT_FILE]": files.report,
      "[BASE_SHA]": range.base,
      "[HEAD_SHA]": range.head,
      "[DIFF_FILE]": range.diff,
    })}\n\nWork from: ${payload.checkout}${decided(payload)}\n\nSubmit the report as data as well: one entry per issue, a spec gap included, with "planMandated" true when the plan or the brief explicitly requires what you flag, and each "Cannot verify from diff" item in "cannotVerify".`,
    returns: TaskReview,
    timeout: "1 hour",
  });
  const serious = review.value.findings.filter((finding) => finding.severity !== "minor");
  outcome.cannotVerify = [...review.value.cannotVerify];
  outcome.minors = review.value.findings.filter((finding) => finding.severity === "minor").map(told);
  let open = serious.map(told);

  let thread = implementer;
  while (open.length > 0 && outcome.fixRounds < TASK_FIX_ROUNDS) {
    const round = ++outcome.fixRounds;
    const findings = open.map((finding) => `- ${finding}`).join("\n");
    const fresh = round === RESUMED_FIX_ROUNDS + 1;
    const fixed = yield* agent(`fix-task-${n}-${round}`, {
      ...(fresh
        ? {
            ...agentProject(payload),
            ...modelFor(payload, "implementer", TIERS[Math.min(TIERS.indexOf(task.tier) + 1, TIERS.length - 1)]),
          }
        : { thread }),
      brief: fresh
        ? `A prior implementer attempted Task ${n} ${round - 1} times; you own it now. Read the report file for what was tried.\n\nTask brief: ${files.brief}\nReport file: ${files.report}. Append your fix report to it: what you changed, the covering tests you ran, the command and the output.\n\nOpen findings:\n${findings}\n\n${contract(payload)}`
        : `The task review left these findings open. Fix them as "After Review Findings" says.\n\n${findings}`,
      returns: Implemented,
      timeout: "2 hours",
    });
    thread = fixed.thread;
    if (fixed.value.status === "blocked") {
      const reason = fixed.value.blocked ?? "no reason given";
      outcome.parked.push(...open.map((finding) => `the fixer was blocked (${reason.slice(0, 200)}): ${finding}`));
      return outcome;
    }
    const fix = yield* facts(`package-${n}-fix-${round}`, () => reviewPackage(payload, range.head));
    if (!fix.diff) continue;
    const again = yield* agent(`re-review-task-${n}-${round}`, {
      ...agentProject(payload),
      ...modelFor(payload, "re-reviewer", "mechanical"),
      brief: `${fill(prompts.reReviewer, {
        "[BRIEF_FILE]": files.brief,
        "[FINDINGS]": findings,
        "[REPORT_FILE]": files.report,
        "[FIX_BASE_SHA]": fix.base,
        "[HEAD_SHA]": fix.head,
        "[DIFF_FILE]": fix.diff,
      })}\n\nWork from: ${payload.checkout}${decided(payload)}\n\nSubmit the report as data as well: in "open" every finding that is NOT ADDRESSED, word for word as listed; new breakage in "breakage"; out-of-scope observations in "outOfScope".`,
      returns: ReReview,
      timeout: "1 hour",
    });
    const broken = again.value.breakage.filter((finding) => finding.severity !== "minor");
    outcome.minors.push(
      ...again.value.outOfScope,
      ...again.value.breakage.filter((finding) => finding.severity === "minor").map(told),
    );
    open = [...again.value.open, ...broken.map(told)];
    range = fix;
  }
  outcome.parked.push(...open.map((finding) => `open after ${TASK_FIX_ROUNDS} fix rounds: ${finding}`));
  return outcome;
};

const implementationTasks = function* (payload) {
  const tasks = yield* step(
    "plan-tasks",
    { returns: PlanTasks },
    Effect.sync(() => planTasks(fs.readFileSync(payload.plan, "utf8"))),
  );
  const unknown = tasks.find((task) => !TIERS.includes(task.tier));
  if (unknown) {
    return yield* stop(
      `Task ${unknown.number} in ${payload.plan} has the tier "${unknown.tier}". Use ${TIERS.join(", ")}.`,
    );
  }
  if (payload.execution === "subagent-driven") {
    if (tasks.length === 0) {
      return yield* stop(
        `No task found in ${payload.plan}. Each task needs a heading "### Task <n>: <title>".`,
      );
    }
    if (payload.startAtTask !== undefined && !tasks.some((task) => task.number === payload.startAtTask)) {
      return yield* stop(`${payload.plan} has no Task ${payload.startAtTask} to start at.`);
    }
  }
  return tasks;
};

const implement = function* (run, payload, prompts) {
  if (!payload.execution) return { entries: [], thread: undefined, skipped: [] };

  const tasks = yield* implementationTasks(payload);
  const entry = (id, title, tier, outcome) => ({
    stage: "implement",
    id,
    title,
    tier,
    model: modelFor(payload, "implementer", tier).model?.model ?? TIER_MODELS[tier].model,
    status: outcome.stopped ? "blocked" : outcome.skipped ? "skipped" : "done",
    summary: outcome.summary,
  });

  if (payload.execution === "native") {
    const tier = tasks.length
      ? TIERS[Math.max(...tasks.map((task) => TIERS.indexOf(task.tier)))]
      : "integration";
    const outcome = yield* runImplementer(payload, "implement", tier, nativeBrief(payload), [CHOICES.retry, CHOICES.stop]);
    const entries = [entry("plan", "The whole plan", tier, outcome)];
    yield* writeLedger("ledger-implement", run, payload, entries);
    if (outcome.stopped) return yield* stop(`${outcome.stopped} ${CONTINUE} with the same input.`);
    return { entries, thread: outcome.thread, skipped: [] };
  }

  const workspace = yield* facts("workspace", () => ({ dir: sdd(payload, "sdd-workspace", payload.plan) }));
  const first =
    payload.startAtTask === undefined
      ? 0
      : tasks.findIndex((task) => task.number === payload.startAtTask);
  const entries = [];
  const skipped = [];
  for (const task of tasks.slice(first)) {
    const n = task.number;
    const files = yield* facts(`brief-${n}`, () => {
      const brief = path.join(workspace.dir, `task-${n}-brief.md`);
      sdd(payload, "task-brief", payload.plan, String(n), brief);
      return {
        brief,
        report: path.join(workspace.dir, `task-${n}-report.md`),
        base: git(payload, "rev-parse", "HEAD"),
      };
    });
    const outcome = yield* runImplementer(
      payload,
      `implement-task-${n}`,
      task.tier,
      taskBrief(payload, prompts, task, files),
      [CHOICES.retry, { value: "skip", description: "Go on without this task" }, CHOICES.stop],
    );
    const review =
      outcome.stopped || outcome.skipped
        ? {}
        : yield* reviewTask(payload, prompts, task, files, outcome.thread);
    entries.push({ ...entry(`task-${n}`, task.title, task.tier, outcome), ...review });
    yield* writeLedger(`ledger-implement-${n}`, run, payload, entries);
    if (outcome.stopped) {
      const note = skipped.length ? `, and "instructions" naming the skipped ${skipped.join("; ")}` : "";
      return yield* stop(`${outcome.stopped} ${CONTINUE} with "startAtTask": ${n}${note}.`);
    }
    if (outcome.skipped) skipped.push(`Task ${n}: ${task.title}`);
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
  const first = yield* agent(role, {
    ...agentProject(payload),
    ...modelFor(payload, role),
    brief: `${roles[role]}\n\n## This run\n\n${workContext(payload)}\n\n${task}\n\n${REPORT_RULES}`,
    returns: Report,
    timeout: "2 hours",
  });
  const { result, ended } = yield* unblock(payload, role, first, {
    blocked: (value) => value.verdict === "blocked",
    choices: [CHOICES.retry, { value: "skip", description: "Go on without this stage" }, CHOICES.stop],
    retry: { returns: Report, timeout: "2 hours" },
  });
  if (ended) return yield* stop(`${ended} ${CONTINUE} without "execution".`);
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

const RULING_CHOICES = [
  { value: "change-code", description: "Fix it in the code, as the finding describes" },
  { value: "instruct", description: "Handle it another way; say how in the reason", requireReason: true },
  { value: "dismiss", description: "Not a problem; nothing changes" },
  { value: "defer", description: "Real, but leave it open for later" },
];

const rule = function* (payload, name, finding, said) {
  const answer = yield* ask(name, {
    kind: "ruling",
    title: `${finding.title} (${finding.severity}, ${finding.role}). ${said}`,
    choices: RULING_CHOICES,
    data: finding,
  });
  const owner = Option.isNone(answer) ? "defer" : answer.value.choice;
  const ownerReason = Option.isNone(answer) ? null : (answer.value.reason ?? null);
  if (!Option.isNone(answer)) {
    payload.answers.push(`Finding "${finding.title}": the owner chose ${owner}${ownerReason ? `. ${ownerReason}` : ""}`);
  }
  return { owner, ownerReason };
};

const ordered = (finding, { owner, ownerReason }) => ({
  ...finding,
  ownerRuling:
    owner === "change-code"
      ? `fix it in the code as the finding describes${ownerReason ? `. ${ownerReason}` : ""}`
      : ownerReason,
});

const fixRound = function* (payload, stage, findings, fixer) {
  const decided = new Map();
  const toFix = [];
  for (const finding of findings) {
    if (!finding.needsOwner) {
      toFix.push(finding);
      continue;
    }
    const ruling = yield* rule(
      payload,
      `owner-${stage}-${finding.id}`,
      finding,
      "The reviewer says the fix depends on your decision.",
    );
    decided.set(finding.id, ruling);
    if (acts(ruling.owner)) toFix.push(ordered(finding, ruling));
  }
  if (toFix.length === 0) {
    return {
      entries: findings.map((finding) => ({ ...finding, ruling: null, reason: null, duplicateOf: null, ...decided.get(finding.id) })),
      fixer,
    };
  }

  const fixed = yield* agent(`fix-${stage}`, {
    ...(fixer ? { thread: fixer } : { ...agentProject(payload), ...modelFor(payload, "fixer") }),
    brief: `Fix the findings below on the branch, in the checkout, and commit each fix. Take each one the way the skill superpowers:receiving-code-review says. Follow the repository's instructions and add no attribution lines to commits. ${guard('give that finding the ruling "needs-owner"')}

${workContext(payload)}

For every finding, return one ruling under its id: "fixed" when you fixed it, "rejected" when the finding is wrong or the fix would make the code worse, and "needs-owner" only when it depends on a decision that belongs to the owner. Give the reason in one or two plain sentences. When two findings describe the same problem, fix it once, and give the later one "duplicateOf" with the first one's id and the same ruling.

${describe(toFix)}`,
    returns: Rulings,
    timeout: "3 hours",
  });

  const byId = new Map(fixed.value.rulings.map((r) => [r.id, r]));
  const entries = [];
  const afterwards = [];
  for (const finding of findings) {
    const early = decided.get(finding.id);
    if (early && !acts(early.owner)) {
      entries.push({ ...finding, ruling: null, reason: null, duplicateOf: null, ...early });
      continue;
    }
    const ruling = byId.get(finding.id) ?? { ruling: "needs-owner", reason: "The fixer gave no ruling." };
    const duplicateOf = ruling.duplicateOf && byId.has(ruling.duplicateOf) ? ruling.duplicateOf : null;
    let late = early ?? { owner: null, ownerReason: null };
    if (!early && ruling.ruling === "needs-owner" && !duplicateOf) {
      late = yield* rule(payload, `rule-${stage}-${finding.id}`, finding, `Fixer: ${ruling.ruling}. ${ruling.reason}`);
      if (acts(late.owner)) afterwards.push(ordered(finding, late));
    }
    entries.push({ ...finding, ruling: ruling.ruling, reason: ruling.reason, duplicateOf, ...late });
  }

  if (afterwards.length > 0) {
    yield* agent(`fix-${stage}-ordered`, {
      thread: fixed.thread,
      brief: `The owner ruled on these findings. Do what each ruling says, and commit what you change.\n\n${describe(afterwards)}`,
      timeout: "2 hours",
    });
  }
  return { entries, fixer: fixed.thread };
};

const recheckReview = function* (payload, prompts, base, entries) {
  const changed = entries.filter((entry) => wasChanged(entry) && !entry.duplicateOf);
  if (changed.length === 0) return entries;
  const fix = yield* facts("package-review-fix", () => reviewPackage(payload, base));
  const verdicts = new Map();
  const broken = [];
  if (fix.diff) {
    const again = yield* agent("recheck-review", {
      ...agentProject(payload),
      ...modelFor(payload, "re-reviewer", "integration"),
      brief: `${fill(prompts.reReviewer, {
        "[BRIEF_FILE]": payload.plan,
        "[FINDINGS]": describe(changed),
        "[REPORT_FILE]": "there is none for this round; judge the fix from the diff",
        "[FIX_BASE_SHA]": fix.base,
        "[HEAD_SHA]": fix.head,
        "[DIFF_FILE]": fix.diff,
      })}\n\nWork from: ${payload.checkout}${decided(payload)}\n\nSubmit the verdicts as data as well, every finding under its id: "closed" for ADDRESSED, "open" for NOT ADDRESSED, and "partly" when the fault it named is gone but something of it is left. For "partly" and "open", say in "remains" what is left, in one sentence. Put new breakage in the fix diff in "breakage".`,
      returns: ReviewRecheck,
      timeout: "1 hour",
    });
    for (const finding of again.value.findings) verdicts.set(finding.id, finding);
    broken.push(
      ...again.value.breakage
        .filter((finding) => finding.severity !== "minor")
        .map((finding, index) => ({
          severity: finding.severity === "critical" ? "critical" : "high",
          title: finding.title,
          detail: finding.detail,
          location: finding.location,
          needsOwner: false,
          id: `recheck-review-${index + 1}`,
          stage: "review",
          role: "re-reviewer",
          ruling: null,
          reason: null,
          duplicateOf: null,
          owner: null,
          ownerReason: null,
          recheck: "open",
          remains: "The fix introduced it.",
        })),
    );
  }
  const unseen = { status: "open", remains: fix.diff ? "The recheck did not report on it." : "The fixer committed nothing." };
  return [
    ...entries.map((entry) => {
      if (!changed.includes(entry)) return entry;
      const verdict = verdicts.get(entry.id) ?? unseen;
      return { ...entry, recheck: verdict.status, remains: verdict.remains ?? null };
    }),
    ...broken,
  ];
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

const loadRoles = function* (request) {
  if (!request.managed) {
    return yield* step(
      "roles",
      { returns: Facts },
      Effect.sync(() => {
        const directory = process.env.AI_SKILLS_AGENTS ?? path.join(os.homedir(), ".claude/agents");
        return Object.fromEntries([...REVIEWERS, ...VERIFIERS].map((role) => [
          role,
          withoutFrontmatter(fs.readFileSync(path.join(directory, `${role}.md`), "utf8")),
        ]));
      }),
    );
  }

  const roles = yield* step(
    "workflow-eligibility",
    { returns: Facts },
    Effect.promise(() => selectedRolePrompts(request)),
  );
  if (roles.error) return yield* stop(`Workflow eligibility failed: ${roles.error}`);
  return roles;
};

const resolveWorkspace = (request, roles) => {
  if (!request.managed) return request;
  return {
    ...request,
    worktree: roles.worktree,
    checkout: roles.checkout,
    instanceId: roles.instance,
    driver: roles.driver,
    roleModels: JSON.parse(roles.models),
    codexFamilies: JSON.parse(roles.codexFamilies ?? "{}"),
  };
};

const withSkippedTasks = (request, skipped) => {
  if (!skipped.length) return request;
  const note = `These plan tasks were skipped on the owner's decision: ${skipped.join("; ")}. Do not implement them and do not report their absence.`;
  return { ...request, instructions: request.instructions ? `${request.instructions}\n\n${note}` : note };
};

const branchReviewBrief = (payload, prompts, whole, entries) => {
  const carried = entries.flatMap((entry) => [
    ...(entry.parked ?? []).map((line) => `- ${entry.id}, parked: ${line}`),
    ...(entry.minors ?? []).map((line) => `- ${entry.id}, minor: ${line}`),
    ...(entry.cannotVerify ?? []).map((line) => `- ${entry.id}, not verified from its diff: ${line}`),
  ]);
  return `${fill(prompts.codeReviewer, {
    "[DESCRIPTION]": `The branch ${payload.branch}, which implements the plan below.`,
    "[PLAN_OR_REQUIREMENTS]": `Plan: ${payload.plan}\nSpec: ${payload.spec}`,
    "[BASE_SHA]": whole.base,
    "[HEAD_SHA]": whole.head,
  })}\n\nThe range is packaged in one file, ${whole.diff}: read it instead of running the git commands above.${carried.length > 0 ? `\n\nThe task reviews left these for you; decide which must be fixed before the branch merges, and report those as findings:\n${carried.join("\n")}` : ""}\n\nIn the data you submit, Critical is "critical", Important is "high" and Minor is "low".`;
};

const skippedStages = (reports) =>
  reports
    .filter(({ result }) => result.value.verdict === "blocked")
    .map(({ role, result }) => `${role}: ${result.value.blocked ?? "no reason given"}`);

const reviewBranch = function* (payload, roles, prompts, built) {
  const whole = yield* facts("package-branch", () =>
    reviewPackage(payload, git(payload, "merge-base", payload.base, "HEAD")),
  );
  if (!whole.diff) return yield* stop(`${payload.branch} has no commit over ${payload.base} to review.`);
  const reviewers = ["branch-reviewer", ...payload.reviews];
  const briefs = { ...roles, "branch-reviewer": branchReviewBrief(payload, prompts, whole, built.entries) };
  const reports = yield* Effect.all(
    reviewers.map((role) =>
      Effect.gen(function* () {
        const result = yield* inspect(payload, briefs, role, "Review the whole branch.");
        return { role, result };
      }),
    ),
    { concurrency: reviewers.length },
  );
  const findings = reports.flatMap(({ role, result }) => collect("review", role, result));
  const beforeFix = yield* facts("head-review", () => ({ head: git(payload, "rev-parse", "HEAD") }));
  const fixed = yield* fixRound(payload, "review", findings, built.thread);
  const entries = yield* recheckReview(payload, prompts, beforeFix.head, fixed.entries);
  return { entries, fixer: fixed.fixer, skipped: skippedStages(reports) };
};

const recheckBrief = (findings, pictured) => {
  const task = findings.length
    ? `The findings below were fixed and the fixes are committed on the branch. Check each one again against the running app. Return every one under its id: "closed" when nothing of it is left, "partly" when the fault it named is gone but something of it is left, and "open" when it is unchanged. For "partly" and "open", say in "remains" what is left, in one sentence.\n\n${describe(findings)}`
    : "Other reviewers' findings were fixed and the fixes are committed on the branch since you verified it. Return no findings.";
  return `${task}${pictured ? `\n\n${RETAKE_RULES}` : ""}\n\n${APP_RULES}`;
};

const visualReview = (screenshots, recheck = false) =>
  `Review the rendered UI against the design reference. Use only these QA screenshots. Ignore QA highlights. ${recheck ? "Leave unverifiable findings open." : "Report missing evidence as blocked."} Do not start the app or inspect code.\n${JSON.stringify(screenshots ?? [])}`;

const verifyBranch = function* (run, payload, roles, fixer) {
  const reports = [];
  for (const role of verifiersFor(payload)) {
    const pictured = payload.rendered && role === "qa-verifier";
    const pictures = pictured ? `\n\n${screenshotRules(screenshotsDir(run))}` : "";
    const reference = pictured && payload.designReference
      ? "\nCheck the UI against the reference on mobile and desktop. Capture both for the main interaction."
      : "";
    const task = role === "frontend-designer"
      ? visualReview(reports[0].result.value.screenshots)
      : `${VERIFIER_TASKS[role]}${pictures}${reference}\n\n${APP_RULES}`;
    const result = yield* inspect(payload, roles, role, task);
    reports.push({ role, result, pictured });
  }

  const findings = reports.flatMap(({ role, result }) => collect("verify", role, result));
  const repaired = yield* fixRound(payload, "verify", findings, fixer);
  const rechecked = new Map();
  let taken = reports[0].result.value.screenshots ?? [];
  for (const { role, result, pictured } of reports) {
    const mine = repaired.entries.filter((entry) => entry.role === role && wasChanged(entry));
    const retake = pictured && (taken.length > 0 || payload.designerReview) && repaired.entries.some(wasChanged);
    if (mine.length === 0 && !retake) continue;
    const recheck = yield* agent(`recheck-${role}`, {
      thread: result.thread,
      brief: role === "frontend-designer"
        ? `Recheck only these findings.\n${describe(mine)}\n${visualReview(taken, true)}`
        : recheckBrief(mine, pictured),
      returns: Recheck,
      timeout: "2 hours",
    });
    if (pictured && (payload.designerReview || recheck.value.screenshots?.length)) {
      taken = recheck.value.screenshots ?? [];
    }
    const byId = new Map(recheck.value.findings.map((finding) => [finding.id, finding]));
    for (const entry of mine) {
      rechecked.set(entry.id, byId.get(entry.id) ?? { status: "open", remains: "The recheck did not report on it." });
    }
  }
  const entries = repaired.entries.map((entry) => ({
    ...entry,
    recheck: rechecked.get(entry.id)?.status ?? null,
    remains: rechecked.get(entry.id)?.remains ?? null,
  }));
  return { entries, fixer: repaired.fixer, skipped: skippedStages(reports), taken };
};

const summarize = (built, reviewed, verified, ledger, screenshots) => {
  const entries = [...reviewed.entries, ...verified.entries];
  const distinct = entries.filter((entry) => !entry.duplicateOf);
  return {
    ledger,
    implemented: built.entries.filter((entry) => entry.status === "done").length,
    skippedTasks: built.skipped,
    findings: distinct.length,
    duplicates: entries.length - distinct.length,
    fixed: distinct.filter((entry) => wasChanged(entry) && (entry.recheck ?? "closed") === "closed").length,
    partly: distinct
      .filter((entry) => entry.recheck === "partly")
      .map((entry) => `${entry.title}: ${entry.remains ?? "no detail given"}`),
    screenshots: screenshots.length,
    dismissed: distinct.filter((entry) => entry.owner === "dismiss").length,
    rejected: distinct
      .filter((entry) => entry.ruling === "rejected" && !entry.owner)
      .map((entry) => `${entry.title} (${entry.severity}, ${entry.role}): ${entry.reason}`),
    open: distinct.filter((entry) => entry.owner === "defer" || entry.recheck === "open").length,
    skipped: [...reviewed.skipped, ...verified.skipped],
  };
};

const publish = function* (payload, summary, screenshots, fixer) {
  const gaps = [
    ...summary.skipped.map((stage) => `skipped ${stage}`),
    ...(summary.open > 0 ? [`${summary.open} finding(s) open`] : []),
    ...summary.partly.map((finding) => `partly fixed: ${finding}`),
  ];

  const opened = yield* agent("pull-request", {
    ...agentProject(payload),
    ...modelFor(payload, "pull-request"),
    brief: `Push the branch ${payload.branch} and open a pull request against ${payload.base}, following the repository's instructions. Add no attribution lines to the commits or the description. Do not merge it.${gaps.length > 0 ? ` End the description with a "Not verified" section that lists exactly these: ${gaps.join("; ")}.` : ""}${screenshots.length > 0 ? ` Show these screenshots in the description's "Screenshots" section and upload them as the using-github skill describes, writing the description file in their folder: ${screenshots.map(({ file, caption }) => `${file} (${caption})`).join("; ")}. If the repository is not on GitHub or the upload fails, open the pull request without them and say so.` : ""}\n\n${workContext(payload)}`,
    returns: Schema.Struct({ url: Schema.String }),
    timeout: "30 minutes",
  });
  const pullRequest = { project: payload.project, url: opened.value.url };
  const settled = { until: "checks", timeout: "2 hours" };
  let standing = yield* pullRequests.wait("checks", pullRequest, settled);
  let checkFixer = fixer;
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
        : { ...agentProject(payload), ...modelFor(payload, "fixer") }),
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
};

const development = (version) => workflow(
  "development",
  {
    version,
    payload: Payload,
    asks: {
      ruling: "Rule on a finding",
      blocked: "Unblock a stage",
    },
  },
  Effect.fn(function* (input, run) {
    const request = { ...input, answers: [], managed: version >= 4 };
    if (version >= 5 && request.rendered) {
      request.reviews = [...new Set([...request.reviews, "design-system-reviewer"])];
      if (request.designerReview && !request.designReference?.trim()) {
        return yield* stop("Visual review needs the chosen prototype path.");
      }
    } else {
      request.designerReview = false;
    }
    yield* title(`${request.execution ? "Development" : "After implementation"}: ${request.branch}`);

    const roles = yield* loadRoles(request);
    const workspace = resolveWorkspace(request, roles);
    const prompts = yield* facts("superpowers", () => templates(workspace.superpowers));

    const built = yield* implement(run, workspace, prompts);
    const payload = withSkippedTasks(workspace, built.skipped);
    const reviewed = yield* reviewBranch(payload, roles, prompts, built);
    const reviewLedger = [...built.entries, ...reviewed.entries];
    yield* writeLedger("ledger-review", run, payload, reviewLedger);

    const verified = yield* verifyBranch(run, payload, roles, reviewed.fixer);
    const ledger = yield* writeLedger("ledger-verify", run, payload, [...reviewLedger, ...verified.entries]);
    const screenshots = yield* step(
      "screenshots",
      { returns: Schema.Array(Screenshot) },
      Effect.sync(() => shown(verified.taken)),
    );

    const summary = summarize(built, reviewed, verified, ledger, screenshots);
    if (!shouldPublish(payload)) return summary;
    return yield* publish(payload, summary, screenshots, verified.fixer);
  }),
);

development(3);
development(4);
development(5);
