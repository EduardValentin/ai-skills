#!/usr/bin/env node

import { createRequire } from "node:module";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";
import fs from "node:fs";

const DEFAULT_TIMEOUT_MS = 30000;
const DEFAULT_STEP_TIMEOUT_MS = 5000;
const SETUP_TIMEOUT_MS = 300000;
const STILL_WINDOW_MS = 200;
const SETUP_KEYS = new Set(["prototype", "real", "params", "teardown"]);
const ROUTE_KEYS = new Set(["url", "status", "json", "body"]);
const PLACEHOLDER = /\{([A-Za-z0-9_-]+)\}/g;

const SIDE_FLAGS = {
  "--prototype-url": ["prototype", "url"],
  "--prototype-component": ["prototype", "component"],
  "--prototype-root": ["prototype", "root"],
  "--prototype-actions": ["prototype", "actions"],
  "--prototype-storage-state": ["prototype", "storageState"],
  "--real-url": ["real", "url"],
  "--real-root": ["real", "root"],
  "--real-actions": ["real", "actions"],
  "--real-storage-state": ["real", "storageState"],
};
const HEADER_FLAGS = { "--prototype-header": "prototype", "--real-header": "real" };
const VALUE_FLAGS = new Set([
  ...Object.keys(SIDE_FLAGS),
  ...Object.keys(HEADER_FLAGS),
  "--out",
  "--manifest",
  "--viewport",
  "--only-viewports",
  "--timeout",
  "--step-timeout",
  "--playwright-from",
  "--color-scheme",
  "--wait-for",
]);

const USAGE = `usage: capture-snapshots.mjs --out DIR (--manifest FILE | --viewport WxH ... SIDE)

Capture one rendered subtree per side and viewport into DIR.

  --out DIR                     output directory (required)
  --manifest FILE               rows from parity_map.py manifest; excludes the per-side flags and --viewport
  --only-viewports WxH,WxH      with --manifest, capture only these viewports
  --viewport WxH                viewport to capture; repeatable; required without --manifest
  --prototype-url URL           prototype page; at least one side URL is required without --manifest
  --prototype-component NAME    prototype React component to snapshot
  --prototype-root SELECTOR     prototype root selector
  --prototype-actions FILE      prototype steps JSON
  --prototype-storage-state FILE  prototype Playwright storage state
  --prototype-header "Name: value"  prototype request header; repeatable
  --real-url URL                real page
  --real-root SELECTOR          real root selector
  --real-actions FILE           real steps JSON
  --real-storage-state FILE     real Playwright storage state
  --real-header "Name: value"   real request header; repeatable
  --timeout MS                  per-page timeout (default ${DEFAULT_TIMEOUT_MS})
  --step-timeout MS             per-step timeout (default ${DEFAULT_STEP_TIMEOUT_MS}, capped at --timeout)
  --playwright-from DIR         project to resolve playwright from (default $PARITY_PLAYWRIGHT_FROM)
  --color-scheme light|dark     emulated color scheme
  --wait-for SELECTOR           selector to wait for before capture
  --headed                      show the browser
  -h, --help                    print this usage and exit 0
`;

const isNonEmptyString = (value) => typeof value === "string" && value.length > 0;
const isMilliseconds = (value) => Number.isInteger(value) && value >= 0;
const isHttpStatus = (value) => Number.isInteger(value) && value >= 100 && value <= 599;

function isRouteAnswer(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  if (Object.keys(value).some((key) => !ROUTE_KEYS.has(key))) return false;
  if (!isNonEmptyString(value.url)) return false;
  if (value.status !== undefined && !isHttpStatus(value.status)) return false;
  if (("json" in value) === ("body" in value)) return false;
  return !("body" in value) || typeof value.body === "string";
}

const STEP_SHAPES = {
  click: { accepts: isNonEmptyString, expects: "a selector string" },
  hover: { accepts: isNonEmptyString, expects: "a selector string" },
  waitFor: { accepts: isNonEmptyString, expects: "a selector string" },
  press: { accepts: isNonEmptyString, expects: "a key name string" },
  fill: {
    accepts: (value) => Array.isArray(value) && value.length === 2 && isNonEmptyString(value[0]) && typeof value[1] === "string",
    expects: "[selector, text]",
  },
  wait: { accepts: (value) => Number.isFinite(value) && value >= 0, expects: "a non-negative number of milliseconds" },
  route: {
    accepts: isRouteAnswer,
    expects: "{url, status?, json | body} with a URL pattern, an HTTP status, and either a JSON value or a text body",
  },
  clock: {
    accepts: (value) => isMilliseconds(value) || (isNonEmptyString(value) && Number.isFinite(Date.parse(value))),
    expects: "an ISO 8601 date-time string or epoch milliseconds",
  },
};
const STEP_KINDS = Object.keys(STEP_SHAPES);
const BEFORE_NAVIGATION = new Set(["route", "clock"]);

class CaptureError extends Error {}

class StepFailure extends Error {
  constructor(index, kind, cause) {
    super(firstLine(cause));
    this.index = index;
    this.kind = kind;
    this.dead = false;
  }
}

function usageError(message) {
  process.stderr.write(`usage: ${message}\n`);
  process.exit(2);
}

function firstLine(error) {
  return String(error && error.message ? error.message : error).split("\n")[0];
}

function parseViewport(value, describe) {
  const match = /^(\d+)x(\d+)$/.exec(value);
  if (!match) usageError(`${describe} must be WxH, got "${value}"`);
  return { width: Number(match[1]), height: Number(match[2]), label: value };
}

function parseHeader(value, flag) {
  const separator = value.indexOf(": ");
  if (separator <= 0) usageError(`${flag} must be "Name: value", got "${value}"`);
  return [value.slice(0, separator), value.slice(separator + 2)];
}

function parseTimeout(value, flag = "--timeout") {
  if (!/^\d+$/.test(value) || Number(value) <= 0) {
    usageError(`${flag} must be a positive integer number of milliseconds, got "${value}"`);
  }
  return Number(value);
}

function emptySide(side) {
  return { side, url: null, component: null, root: null, actions: null, storageState: null, headers: {} };
}

function parseArgs(argv) {
  const options = {
    out: null,
    manifest: null,
    onlyViewports: null,
    viewports: [],
    timeout: DEFAULT_TIMEOUT_MS,
    stepTimeout: null,
    playwrightFrom: process.env.PARITY_PLAYWRIGHT_FROM || null,
    colorScheme: null,
    waitFor: null,
    headed: false,
    prototype: emptySide("prototype"),
    real: emptySide("real"),
  };
  const seenSideFlags = new Set();

  const takeValue = (index, flag) => {
    if (index + 1 >= argv.length) usageError(`${flag} requires a value`);
    return argv[index + 1];
  };

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--help" || arg === "-h") {
      process.stdout.write(USAGE);
      process.exit(0);
    }
    if (arg === "--headed") {
      options.headed = true;
      continue;
    }
    if (!VALUE_FLAGS.has(arg)) usageError(`unrecognized argument "${arg}"`);
    const value = takeValue(i, arg);
    i += 1;
    if (SIDE_FLAGS[arg]) {
      const [side, field] = SIDE_FLAGS[arg];
      options[side][field] = value;
      seenSideFlags.add(arg);
      continue;
    }
    if (HEADER_FLAGS[arg]) {
      const [name, headerValue] = parseHeader(value, arg);
      options[HEADER_FLAGS[arg]].headers[name] = headerValue;
      seenSideFlags.add(arg);
      continue;
    }
    switch (arg) {
      case "--out":
        options.out = value;
        break;
      case "--manifest":
        options.manifest = value;
        break;
      case "--viewport":
        options.viewports.push(parseViewport(value, "--viewport"));
        break;
      case "--only-viewports":
        options.onlyViewports = new Set(value.split(",").map((entry) => parseViewport(entry, "--only-viewports entry").label));
        break;
      case "--timeout":
        options.timeout = parseTimeout(value);
        break;
      case "--step-timeout":
        options.stepTimeout = parseTimeout(value, "--step-timeout");
        break;
      case "--playwright-from":
        options.playwrightFrom = value;
        break;
      case "--color-scheme":
        if (value !== "light" && value !== "dark") usageError(`--color-scheme must be light or dark, got "${value}"`);
        options.colorScheme = value;
        break;
      case "--wait-for":
        options.waitFor = value;
        break;
      default:
        usageError(`unrecognized argument "${arg}"`);
    }
  }

  if (options.stepTimeout === null) options.stepTimeout = Math.min(DEFAULT_STEP_TIMEOUT_MS, options.timeout);
  validateOptions(options, seenSideFlags);
  return options;
}

function validateOptions(options, seenSideFlags) {
  if (!options.out) usageError("--out is required");
  if (options.manifest) {
    const conflicts = [...seenSideFlags];
    if (options.viewports.length > 0) conflicts.push("--viewport");
    if (conflicts.length > 0) usageError(`--manifest cannot be combined with ${conflicts.join(", ")}`);
    return;
  }
  if (options.onlyViewports) usageError("--only-viewports requires --manifest");
  if (options.viewports.length === 0) usageError("at least one --viewport is required");
  if (!options.prototype.url && !options.real.url) usageError("at least one of --prototype-url or --real-url is required");

  for (const side of [options.prototype, options.real]) {
    const urlFlag = `--${side.side}-url`;
    const orphans = [...seenSideFlags].filter((flag) => flag !== urlFlag && flag.startsWith(`--${side.side}-`));
    if (!side.url && orphans.length > 0) {
      usageError(`${orphans.join(", ")} ${orphans.length > 1 ? "require" : "requires"} ${urlFlag}`);
    }
  }
  if (options.prototype.url && Boolean(options.prototype.component) === Boolean(options.prototype.root)) {
    usageError("--prototype-url requires exactly one of --prototype-component or --prototype-root");
  }
  if (options.real.url && !options.real.root) usageError("--real-url requires --real-root");
}

function loadJson(file, describe) {
  try {
    return JSON.parse(fs.readFileSync(file, "utf8"));
  } catch (error) {
    return usageError(`${describe} ${file}: ${firstLine(error)}`);
  }
}

function parseStep(step, where) {
  const keys = step && typeof step === "object" && !Array.isArray(step) ? Object.keys(step) : [];
  if (keys.length !== 1) usageError(`${where}: each step is an object with exactly one key (${STEP_KINDS.join(", ")})`);
  const [kind] = keys;
  const shape = STEP_SHAPES[kind];
  if (!shape) usageError(`${where}: unknown step "${kind}" (expected one of ${STEP_KINDS.join(", ")})`);
  if (!shape.accepts(step[kind])) usageError(`${where}: "${kind}" expects ${shape.expects}`);
  return { kind, value: step[kind] };
}

function loadRecipe(file) {
  const steps = loadJson(file, "actions file");
  if (!Array.isArray(steps)) usageError(`actions file ${file} must be a JSON array of steps`);
  return steps.map((step, index) => parseStep(step, `actions file ${file} step ${index}`));
}

function loadRecipes(files) {
  const recipes = new Map([[null, []]]);
  for (const file of files) {
    if (file && !recipes.has(file)) recipes.set(file, loadRecipe(file));
  }
  return recipes;
}

function parseAuth(entry, where, fail = usageError) {
  const auth = { storageState: null, headers: {} };
  if (entry === undefined || entry === null) return auth;
  if (typeof entry !== "object" || Array.isArray(entry)) fail(`${where} must be an object with "storageState" and/or "headers"`);
  if (entry.storageState !== undefined && entry.storageState !== null) {
    if (!isNonEmptyString(entry.storageState)) fail(`${where}.storageState must be a file path`);
    auth.storageState = entry.storageState;
  }
  if (entry.headers !== undefined && entry.headers !== null) {
    const headers = entry.headers;
    const valid = typeof headers === "object" && !Array.isArray(headers) && Object.values(headers).every((value) => typeof value === "string");
    if (!valid) fail(`${where}.headers must be an object of header name to string value`);
    auth.headers = headers;
  }
  return auth;
}

function parseManifestRow(row, index, file) {
  const where = `manifest ${file} row ${index}`;
  for (const key of ["id", "protoRoute", "realRoute", "realRoot", "shareProto"]) {
    if (!isNonEmptyString(row[key])) usageError(`${where}: "${key}" must be a non-empty string`);
  }
  if (Boolean(row.protoComponent) === Boolean(row.protoRoot)) {
    usageError(`${where} (${row.id}): exactly one of "protoComponent" or "protoRoot" is required`);
  }
  if (!Array.isArray(row.viewports)) usageError(`${where} (${row.id}): "viewports" must be an array of WxH strings`);
  const steps = {};
  for (const key of ["protoSteps", "realSteps"]) {
    const value = row[key] === undefined ? [] : row[key];
    if (!Array.isArray(value)) usageError(`${where}: "${key}" must be an array of steps`);
    steps[key] = value.map((step, index) => parseStep(step, `${where} ${key} step ${index}`));
  }
  return {
    id: row.id,
    protoRoute: row.protoRoute,
    realRoute: row.realRoute,
    protoComponent: row.protoComponent || null,
    protoRoot: row.protoRoot || null,
    realRoot: row.realRoot,
    viewports: row.viewports.map((value) => parseViewport(value, `${where} (${row.id}) viewport`)),
    protoSteps: steps.protoSteps,
    realSteps: steps.realSteps,
    shareProto: row.shareProto,
    env: Array.isArray(row.env) ? row.env.filter(isNonEmptyString) : [],
  };
}

function directoryUrl(value, where) {
  let url;
  try {
    url = new URL(value);
  } catch {
    return usageError(`${where} is not an absolute URL: "${value}"`);
  }
  if (!url.pathname.endsWith("/")) url.pathname += "/";
  return url.href;
}

function samePrototype(row, source) {
  return row.protoRoute === source.protoRoute
    && row.protoComponent === source.protoComponent
    && row.protoRoot === source.protoRoot
    && JSON.stringify(row.protoSteps) === JSON.stringify(source.protoSteps);
}

function loadManifest(file) {
  const data = loadJson(file, "manifest");
  if (!data || typeof data !== "object" || !Array.isArray(data.rows)) usageError(`manifest ${file}: "rows" must be an array`);
  for (const key of ["prototypeUrl", "realUrl"]) {
    if (!isNonEmptyString(data[key])) usageError(`manifest ${file}: "${key}" must be a non-empty string`);
  }
  if (data.setup !== undefined && !isNonEmptyString(data.setup)) usageError(`manifest ${file}: "setup" must be a file path`);
  const rows = data.rows.map((row, index) => parseManifestRow(row, index, file));
  const rowsById = new Map();
  for (const row of rows) {
    if (rowsById.has(row.id)) usageError(`manifest ${file}: duplicate row id "${row.id}"`);
    rowsById.set(row.id, row);
  }
  for (const row of rows) {
    const source = rowsById.get(row.shareProto);
    if (!source) usageError(`manifest ${file} row ${row.id}: shareProto "${row.shareProto}" names no row`);
    if (!samePrototype(row, source)) {
      usageError(`manifest ${file} row ${row.id}: shareProto "${source.id}" names a row with a different prototype route, root or steps`);
    }
  }
  return {
    prototypeUrl: directoryUrl(data.prototypeUrl, `manifest ${file}: "prototypeUrl"`),
    realUrl: directoryUrl(data.realUrl, `manifest ${file}: "realUrl"`),
    prototype: parseAuth(data.prototype, `manifest ${file}: "prototype"`),
    real: parseAuth(data.real, `manifest ${file}: "real"`),
    setup: data.setup ? path.resolve(data.setup) : null,
    rows,
  };
}

function warnUnsetEnv(manifest) {
  for (const row of manifest.rows) {
    const missing = row.env.filter((entry) => {
      const separator = entry.indexOf("=");
      if (separator < 0) return false;
      return process.env[entry.slice(0, separator)] !== entry.slice(separator + 1);
    });
    if (missing.length > 0) console.error(`warning: row ${row.id}: its map note names ${missing.join(", ")}, which this run does not have`);
  }
}

function lastLine(text) {
  const lines = String(text || "").split("\n").map((line) => line.trim()).filter(Boolean);
  return lines.length > 0 ? lines[lines.length - 1] : "no output on stderr";
}

function runSetupCommand(setup, action, input) {
  const result = spawnSync(setup.file, [action], {
    cwd: setup.cwd,
    env: setup.env,
    input,
    encoding: "utf8",
    timeout: SETUP_TIMEOUT_MS,
    maxBuffer: 16 * 1024 * 1024,
  });
  const label = `setup ${setup.file} ${action}`;
  if (result.error) return { failure: `${label}: ${firstLine(result.error)}` };
  if (result.status !== 0) {
    const how = result.status === null ? `was killed by ${result.signal}` : `exited ${result.status}`;
    return { failure: `${label} ${how}: ${lastLine(result.stderr)}` };
  }
  return { stdout: result.stdout };
}

function startSetup(manifest, options) {
  const setup = {
    file: manifest.setup,
    cwd: path.dirname(path.dirname(manifest.setup)),
    env: {
      ...process.env,
      PARITY_PROTOTYPE_URL: manifest.prototypeUrl,
      PARITY_REAL_URL: manifest.realUrl,
      PARITY_OUT: path.resolve(options.out),
    },
  };
  const started = runSetupCommand(setup, "start");
  if (started.failure) throw new CaptureError(started.failure);
  try {
    setup.data = JSON.parse(started.stdout);
  } catch (error) {
    throw new CaptureError(`setup ${setup.file} start printed invalid JSON: ${firstLine(error)}`);
  }
  setup.output = started.stdout;
  setup.teardown = Boolean(setup.data && setup.data.teardown === true);
  return setup;
}

function stopSetup(setup) {
  const stopped = runSetupCommand(setup, "stop", setup.output);
  if (stopped.failure) console.error(`warning: ${stopped.failure}`);
}

function setupOutput(setup) {
  const where = `setup ${setup.file} start output`;
  const fail = (message) => {
    throw new CaptureError(message);
  };
  const data = setup.data;
  if (!data || typeof data !== "object" || Array.isArray(data)) fail(`${where} must be a JSON object`);
  const unknown = Object.keys(data).find((key) => !SETUP_KEYS.has(key));
  if (unknown) fail(`${where} has unknown key "${unknown}" (expected ${[...SETUP_KEYS].join(", ")})`);
  if (data.teardown !== undefined && typeof data.teardown !== "boolean") fail(`${where}: "teardown" must be true or false`);
  const params = data.params === undefined ? {} : data.params;
  const validParams = params && typeof params === "object" && !Array.isArray(params)
    && Object.values(params).every((value) => typeof value === "string" || Number.isFinite(value));
  if (!validParams) fail(`${where}: "params" must be an object of name to string or number`);
  const sideAuth = (side) => {
    const auth = parseAuth(data[side], `${where}: "${side}"`, fail);
    return { ...auth, storageState: auth.storageState && path.resolve(setup.cwd, auth.storageState) };
  };
  return { prototype: sideAuth("prototype"), real: sideAuth("real"), params };
}

function mergeAuth(base, extra) {
  return { storageState: extra.storageState || base.storageState, headers: { ...base.headers, ...extra.headers } };
}

function missingParams(route, params) {
  return [...route.matchAll(PLACEHOLDER)].map((match) => match[1]).filter((name) => !Object.hasOwn(params, name));
}

function fillRoute(route, params) {
  return route.replace(PLACEHOLDER, (placeholder, name) => (
    Object.hasOwn(params, name) ? encodeURIComponent(String(params[name])) : placeholder
  ));
}

function applySetup(manifest, setup) {
  let params = {};
  if (setup) {
    const output = setupOutput(setup);
    manifest.prototype = mergeAuth(manifest.prototype, output.prototype);
    manifest.real = mergeAuth(manifest.real, output.real);
    params = output.params;
  }
  const problems = [];
  for (const row of manifest.rows) {
    for (const [key, side] of [["realRoute", "real"], ["protoRoute", "prototype"]]) {
      for (const name of missingParams(row[key], params)) {
        problems.push(`row ${row.id}: ${side} route "${row[key]}" needs parameter "${name}", ${setup ? "which the setup did not print" : "and the manifest names no setup"}`);
      }
      row[key] = fillRoute(row[key], params);
    }
  }
  return problems;
}

function tryRequire(localRequire, spec) {
  try {
    return localRequire(spec);
  } catch (error) {
    if (error.code === "MODULE_NOT_FOUND") return null;
    throw error;
  }
}

function packageVersion(localRequire, spec) {
  try {
    return localRequire(`${spec}/package.json`).version;
  } catch {
    return "unknown";
  }
}

function resolvePlaywright(options, setupFile) {
  const hostRequire = createRequire(import.meta.url);
  const attempts = [];
  const resolveFrom = (label, localRequire, specs) => {
    for (const spec of specs) {
      attempts.push(`${label}:${spec}`);
      const loaded = tryRequire(localRequire, spec);
      if (!loaded) continue;
      const chromium = loaded.chromium || (loaded.default && loaded.default.chromium);
      if (!chromium) continue;
      let location = label;
      try {
        location = localRequire.resolve(spec);
      } catch {
        // keep the label
      }
      return { playwright: { chromium }, version: packageVersion(localRequire, spec), location };
    }
    return null;
  };
  const fromDirectory = (dir) => createRequire(path.join(path.resolve(dir), "noop.js"));
  const bare = ["playwright", "@playwright/test"];

  const found = options.playwrightFrom ? resolveFrom(options.playwrightFrom, fromDirectory(options.playwrightFrom), bare) : null;
  if (found) return found;

  const direct = resolveFrom("skill", hostRequire, ["playwright"]);
  if (direct) return direct;
  for (const entry of (process.env.NODE_PATH || "").split(path.delimiter).filter(Boolean)) {
    const viaNodePath = resolveFrom(entry, hostRequire, [path.join(entry, "playwright"), path.join(entry, "@playwright", "test")]);
    if (viaNodePath) return viaNodePath;
  }
  const projectFolders = [setupFile ? path.dirname(setupFile) : null, process.cwd()].filter(Boolean);
  for (const dir of projectFolders) {
    const viaProject = resolveFrom(dir, fromDirectory(dir), bare);
    if (viaProject) return viaProject;
  }

  process.stderr.write(
    `playwright is not installed: tried ${attempts.join(", ")}; install playwright or @playwright/test in the project, set NODE_PATH, or pass --playwright-from <dir> (PARITY_PLAYWRIGHT_FROM)\n`,
  );
  return process.exit(2);
}

function countNodes(node) {
  let total = 1;
  for (const child of node.children || []) total += countNodes(child);
  return total;
}

function countDirectChildren(node) {
  let total = 0;
  for (const child of node.children || []) total += child.wrapper ? countDirectChildren(child) : 1;
  return total;
}

class ContextPool {
  constructor(browser, colorScheme) {
    this.browser = browser;
    this.colorScheme = colorScheme;
    this.contexts = new Map();
  }

  async acquire(side, viewport, auth) {
    const key = JSON.stringify([side, viewport.label, auth.storageState || "", this.colorScheme || "", auth.headers]);
    if (this.contexts.has(key)) return this.contexts.get(key);
    const context = await this.create(viewport, auth);
    this.contexts.set(key, context);
    return context;
  }

  async create(viewport, auth) {
    const contextOptions = { viewport: { width: viewport.width, height: viewport.height } };
    if (this.colorScheme) contextOptions.colorScheme = this.colorScheme;
    if (auth.storageState) contextOptions.storageState = auth.storageState;
    const context = await this.browser.newContext(contextOptions);
    if (Object.keys(auth.headers).length > 0) await context.setExtraHTTPHeaders(auth.headers);
    return context;
  }

  async closeAll() {
    for (const context of this.contexts.values()) await context.close();
    this.contexts.clear();
  }
}

async function runStep(page, step, timeout) {
  const { kind, value } = step;
  if (kind === "click") return page.click(value, { timeout });
  if (kind === "hover") return page.hover(value, { timeout });
  if (kind === "press") return page.keyboard.press(value);
  if (kind === "fill") return page.fill(value[0], value[1], { timeout });
  if (kind === "wait") return page.waitForTimeout(value);
  return page.waitForSelector(value, { timeout });
}

function routeAnswer(value) {
  const answer = { status: value.status === undefined ? 200 : value.status };
  if ("json" in value) answer.json = value.json;
  else answer.body = value.body;
  return answer;
}

async function prepareNavigation(page, steps) {
  for (const [index, { kind, value }] of steps.entries()) {
    try {
      if (kind === "route") await page.route(value.url, (route) => route.fulfill(routeAnswer(value)));
      if (kind === "clock") await page.clock.setFixedTime(value);
    } catch (error) {
      throw new StepFailure(index, kind, error);
    }
  }
}

function stepSelector({ kind, value }) {
  if (kind === "fill") return value[0];
  return kind === "click" || kind === "hover" || kind === "waitFor" ? value : null;
}

async function matchesNothing(page, step) {
  const selector = stepSelector(step);
  if (!selector) return false;
  try {
    return (await page.locator(selector).count()) === 0;
  } catch {
    return false;
  }
}

async function stepFailure(page, index, step, error, stepTimeout) {
  const failure = new StepFailure(index, step.kind, error);
  if (error && error.name === "TimeoutError" && await matchesNothing(page, step)) {
    failure.dead = true;
    failure.message = `${stepSelector(step)} matched no element after ${stepTimeout} ms`;
  }
  return failure;
}

async function runRecipe(page, steps, { timeout, stepTimeout }) {
  for (const [index, step] of steps.entries()) {
    if (BEFORE_NAVIGATION.has(step.kind)) continue;
    try {
      await runStep(page, step, stepTimeout);
    } catch (error) {
      throw await stepFailure(page, index, step, error, stepTimeout);
    }
  }
  await page.mouse.move(0, 0);
  await page.waitForLoadState("networkidle", { timeout });
}

function rootIsAttached(root) {
  let found = null;
  try {
    found = document.querySelector(root);
  } catch {
    found = null;
  }
  if (found) return true;
  const escaped = root.replace(/["\\]/g, "\\$&");
  return document.querySelector(`[data-parity-root="${escaped}"]`) !== null;
}

function componentHasRoots(name) {
  if (typeof globalThis.parityFindReactRoots !== "function") return false;
  const roots = globalThis.parityFindReactRoots([name]).roots;
  return Boolean(roots && roots[name] && roots[name].length > 0);
}

function readinessTimeout(message) {
  return (error) => {
    if (error && error.name === "TimeoutError") throw new CaptureError(message);
    throw error;
  };
}

async function awaitComponent(page, job, runtime) {
  const { timeout } = runtime.options;
  await page.addScriptTag({ path: runtime.rootFinderPath });
  await page.waitForFunction(componentHasRoots, job.component, { timeout, polling: 100 })
    .catch(readinessTimeout(`no roots found for component "${job.component}" within ${timeout} ms`));
}

async function awaitRoot(page, job, runtime) {
  const { timeout } = runtime.options;
  await page.waitForFunction(rootIsAttached, job.root, { timeout, polling: 100 })
    .catch(readinessTimeout(`root "${job.root}" did not appear within ${timeout} ms`));
}

function fontsAndTwoFrames() {
  const fontsReady = document.fonts ? document.fonts.ready : Promise.resolve();
  return fontsReady.then(() => new Promise((resolve) => {
    requestAnimationFrame(() => requestAnimationFrame(resolve));
  }));
}

async function awaitPaint(page, timeout) {
  let timer;
  const expired = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new CaptureError(`fonts and paint did not settle within ${timeout} ms`)), timeout);
  });
  try {
    await Promise.race([page.evaluate(fontsAndTwoFrames), expired]);
  } finally {
    clearTimeout(timer);
  }
}

function noFiniteAnimationRunning() {
  if (typeof document.getAnimations !== "function") return true;
  return document.getAnimations().every((animation) => {
    if (animation.playState !== "running" && animation.playState !== "pending") return true;
    const timing = animation.effect ? animation.effect.getComputedTiming() : null;
    return !timing || !Number.isFinite(timing.endTime);
  });
}

async function awaitAnimations(page, timeout) {
  await page.waitForFunction(noFiniteAnimationRunning, null, { timeout, polling: "raf" })
    .catch(readinessTimeout(`animations did not finish within ${timeout} ms`));
}

function layoutIsStill({ root, windowMs }) {
  const findRoot = () => {
    let found = null;
    try {
      found = document.querySelector(root);
    } catch {
      found = null;
    }
    return found || document.querySelector(`[data-parity-root="${root.replace(/["\\]/g, "\\$&")}"]`);
  };
  const describe = (element, top) => {
    const segments = [];
    for (let node = element; node && node !== top; node = node.parentElement) {
      const tag = node.tagName.toLowerCase();
      let index = 1;
      for (let sibling = node.previousElementSibling; sibling; sibling = sibling.previousElementSibling) {
        if (sibling.tagName.toLowerCase() === tag) index += 1;
      }
      segments.unshift(`${tag}:nth-of-type(${index})`);
    }
    return [top.tagName.toLowerCase(), ...segments].join(" > ");
  };
  const top = findRoot();
  if (!top) return true;
  const spinning = typeof document.getAnimations === "function"
    ? document.getAnimations()
      .filter((animation) => animation.playState === "running" && animation.effect && animation.effect.target
        && !Number.isFinite(animation.effect.getComputedTiming().endTime))
      .map((animation) => animation.effect.target)
    : [];
  const elements = [top, ...top.querySelectorAll("*")].filter((element) => !spinning.some((target) => target.contains(element)));
  const boxes = elements.map((element) => {
    const box = element.getBoundingClientRect();
    return [box.x, box.y, box.width, box.height];
  });
  const paints = [];
  for (let node = top; node; node = node.parentElement) {
    if (spinning.some((target) => target.contains(node))) continue;
    const computed = getComputedStyle(node);
    paints.push({ node, opacity: computed.opacity, transform: computed.transform });
  }
  const now = performance.now();
  const previous = globalThis.__parityLayout;
  globalThis.__parityLayout = { elements, boxes, paints, since: now, moving: null };
  if (!previous) return false;
  globalThis.__parityLayout.moving = previous.moving;
  if (previous.elements.length !== elements.length || previous.paints.length !== paints.length) return false;
  const repainted = paints.findIndex((paint, index) => paint.node !== previous.paints[index].node
    || paint.opacity !== previous.paints[index].opacity || paint.transform !== previous.paints[index].transform);
  if (repainted >= 0) {
    const property = paints[repainted].opacity !== previous.paints[repainted].opacity ? "opacity" : "transform";
    globalThis.__parityLayout.moving = `${describe(paints[repainted].node, top.contains(paints[repainted].node) ? top : paints[repainted].node)} ${property}`;
    return false;
  }
  const changed = elements.findIndex((element, index) => element !== previous.elements[index]
    || boxes[index].some((value, edge) => Math.abs(value - previous.boxes[index][edge]) > 0.01));
  if (changed >= 0) {
    globalThis.__parityLayout.moving = describe(elements[changed], top);
    return false;
  }
  Object.assign(globalThis.__parityLayout, { since: previous.since, moving: previous.moving });
  return now - previous.since >= windowMs;
}

async function awaitStillLayout(page, root, timeout) {
  await page.waitForFunction(layoutIsStill, { root, windowMs: STILL_WINDOW_MS }, { timeout, polling: "raf" })
    .catch(async (error) => {
      if (!error || error.name !== "TimeoutError") throw error;
      const moving = await page.evaluate(() => globalThis.__parityLayout && globalThis.__parityLayout.moving).catch(() => null);
      throw new CaptureError(`layout did not settle within ${timeout} ms${moving ? `: "${moving}" still moves` : ""}`);
    });
}

async function awaitSettled(page, timeout) {
  await page.waitForLoadState("networkidle", { timeout });
  await awaitPaint(page, timeout);
}

async function awaitReady(page, job, runtime) {
  const { timeout } = runtime.options;
  await page.waitForLoadState("networkidle", { timeout });
  if (job.component) await awaitComponent(page, job, runtime);
  else await awaitRoot(page, job, runtime);
  await awaitAnimations(page, timeout);
  const root = job.component ? await resolvePrototypeRoot(page, job, runtime.rootFinderPath) : job.root;
  await awaitStillLayout(page, root, timeout);
  await awaitPaint(page, timeout);
  return root;
}

async function resolvePrototypeRoot(page, job, rootFinderPath) {
  await page.addScriptTag({ path: rootFinderPath });
  const found = await page.evaluate((names) => globalThis.parityFindReactRoots(names), [job.component]);
  if (found.error) throw new CaptureError(found.error);
  const roots = (found.roots && found.roots[job.component]) || [];
  if (roots.length === 0) throw new CaptureError(`no roots found for component "${job.component}"`);
  if (roots.length > 1) {
    const selectors = roots.map((entry) => entry.selector).join(", ");
    throw new CaptureError(`${roots.length} roots found for component "${job.component}": ${selectors}`);
  }
  return roots[0].selector;
}

function writeSnapshot(filePath, snapshot) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.rmSync(filePath, { force: true });
  fs.writeFileSync(filePath, JSON.stringify(snapshot));
}

function summaryOf(snapshot, stepCount) {
  const { tag, role, name, geometry } = snapshot.root;
  const nodes = `${countNodes(snapshot.root)} nodes children=${countDirectChildren(snapshot.root)}`;
  const steps = stepCount > 0 ? ` steps=${stepCount}` : "";
  return `${nodes}${steps} root=${tag} ${role} "${name}" ${geometry.width}x${geometry.height}`;
}

function summaryLine(job, summary, sharedFrom = null) {
  const shared = sharedFrom ? ` (shared from ${sharedFrom})` : "";
  return `${job.side} ${job.viewport.label} ${summary}${shared} -> ${job.filePath}`;
}

function describeFailure(job, error, note = "") {
  const prefix = `${job.side} ${job.viewport.label}`;
  const line = error instanceof StepFailure
    ? `${prefix} step ${error.index} ${error.kind}: ${error.message}${note}`
    : `${prefix}: ${firstLine(error)}`;
  return job.rowId ? `${line} (row ${job.rowId})` : line;
}

async function captureOne(job, runtime) {
  const { options, snapshotScriptPath } = runtime;
  const fixedClock = job.steps.some((step) => step.kind === "clock");
  const context = fixedClock
    ? await runtime.pool.create(job.viewport, job.auth)
    : await runtime.pool.acquire(job.side, job.viewport, job.auth);
  const page = await context.newPage();
  try {
    await prepareNavigation(page, job.steps);
    await page.goto(job.url, { waitUntil: "load", timeout: options.timeout });
    if (options.waitFor) await page.waitForSelector(options.waitFor, { timeout: options.timeout });
    if (job.steps.some((step) => !BEFORE_NAVIGATION.has(step.kind))) await awaitSettled(page, options.timeout);
    await runRecipe(page, job.steps, options);
    const resolvedRoot = await awaitReady(page, job, runtime);

    await page.addScriptTag({ path: snapshotScriptPath });
    const snapshot = await page.evaluate((root) => globalThis.paritySnapshot(root), resolvedRoot);
    if (snapshot && snapshot.error) throw new CaptureError(`${snapshot.error} for root "${resolvedRoot}"`);

    writeSnapshot(job.filePath, snapshot);
    return summaryOf(snapshot, job.steps.length);
  } finally {
    await page.close();
    if (fixedClock) await context.close();
  }
}

const deadKey = (job) => `${job.rowId || ""} ${job.side}`;

async function runCapture(job, runtime, remainingViewports = 0) {
  if (runtime.deadSteps.has(deadKey(job))) return null;
  try {
    const summary = await captureOne(job, runtime);
    console.log(summaryLine(job, summary));
    return summary;
  } catch (error) {
    runtime.failed = true;
    if (error instanceof StepFailure && error.dead) {
      runtime.deadSteps.add(deadKey(job));
      const skipped = remainingViewports > 0 ? `; skipped ${remainingViewports} more viewports` : "";
      console.error(describeFailure(job, error, skipped));
    } else {
      console.error(describeFailure(job, error));
    }
    return null;
  }
}

function sideJob(side, viewport, runtime) {
  return {
    side: side.side,
    rowId: null,
    viewport,
    url: side.url,
    component: side.component,
    root: side.root,
    steps: runtime.recipes.get(side.actions),
    auth: { storageState: side.storageState, headers: side.headers },
    filePath: path.join(runtime.options.out, `${side.side}-${viewport.label}.json`),
  };
}

async function runSides(runtime) {
  const { options } = runtime;
  for (const [index, viewport] of options.viewports.entries()) {
    const remaining = options.viewports.length - index - 1;
    for (const side of [options.prototype, options.real]) {
      if (side.url) await runCapture(sideJob(side, viewport, runtime), runtime, remaining);
    }
  }
}

function rowFilePath(rowId, side, viewport, outDir) {
  return path.join(outDir, rowId, `${side}-${viewport.label}.json`);
}

function prototypeJob(manifest, row, viewport, runtime) {
  return {
    side: "prototype",
    rowId: row.id,
    viewport,
    url: new URL(row.protoRoute, manifest.prototypeUrl).href,
    component: row.protoComponent,
    root: row.protoRoot,
    steps: row.protoSteps,
    auth: manifest.prototype,
    filePath: rowFilePath(row.id, "prototype", viewport, runtime.options.out),
  };
}

function realJob(manifest, row, viewport, runtime) {
  return {
    side: "real",
    rowId: row.id,
    viewport,
    url: new URL(row.realRoute, manifest.realUrl).href,
    component: null,
    root: row.realRoot,
    steps: row.realSteps,
    auth: manifest.real,
    filePath: rowFilePath(row.id, "real", viewport, runtime.options.out),
  };
}

function linkOrCopy(from, to) {
  fs.mkdirSync(path.dirname(to), { recursive: true });
  fs.rmSync(to, { force: true });
  try {
    fs.linkSync(from, to);
  } catch {
    fs.copyFileSync(from, to);
  }
}

function sharePrototype(row, source, viewport, summary, runtime) {
  const outDir = runtime.options.out;
  const target = { side: "prototype", viewport, filePath: rowFilePath(row.id, "prototype", viewport, outDir) };
  if (!summary) {
    runtime.failed = true;
    if (!runtime.unsharedRows.has(row.id)) {
      runtime.unsharedRows.add(row.id);
      console.error(`prototype ${viewport.label}: shared prototype from ${source.id} was not captured (row ${row.id})`);
    }
    return;
  }
  linkOrCopy(rowFilePath(source.id, "prototype", viewport, outDir), target.filePath);
  console.log(summaryLine(target, summary, source.id));
}

async function runManifest(manifest, runtime) {
  const rowsById = new Map(manifest.rows.map((row) => [row.id, row]));
  const prototypeSummaries = new Map();
  const ensurePrototype = async (source, viewport, remaining) => {
    const key = `${source.id} ${viewport.label}`;
    if (!prototypeSummaries.has(key)) {
      prototypeSummaries.set(key, await runCapture(prototypeJob(manifest, source, viewport, runtime), runtime, remaining));
    }
    return prototypeSummaries.get(key);
  };

  const { onlyViewports } = runtime.options;
  for (const row of manifest.rows) {
    const viewports = onlyViewports ? row.viewports.filter((viewport) => onlyViewports.has(viewport.label)) : row.viewports;
    if (viewports.length === 0) {
      console.error(`skip ${row.id}: no viewports`);
      continue;
    }
    const source = rowsById.get(row.shareProto);
    for (const [index, viewport] of viewports.entries()) {
      const remaining = viewports.length - index - 1;
      const summary = await ensurePrototype(source, viewport, remaining);
      if (source !== row) sharePrototype(row, source, viewport, summary, runtime);
      await runCapture(realJob(manifest, row, viewport, runtime), runtime, remaining);
    }
  }
}

async function launchChromium({ playwright, version, location }, options) {
  try {
    return await playwright.chromium.launch({ headless: !options.headed });
  } catch (error) {
    if (!/Executable doesn't exist/.test(String(error && error.message))) throw error;
    throw new CaptureError(
      `chromium is not installed for playwright ${version} (${location}); run "npx playwright@${version} install chromium", or pass --playwright-from <dir> (PARITY_PLAYWRIGHT_FROM) for the project whose Playwright matches the installed browsers`,
    );
  }
}

async function captureAll(playwright, options, manifest, recipes) {
  const here = path.dirname(fileURLToPath(import.meta.url));
  const browser = await launchChromium(playwright, options);
  const runtime = {
    options,
    recipes,
    pool: new ContextPool(browser, options.colorScheme),
    rootFinderPath: path.join(here, "find-react-roots.browser.js"),
    snapshotScriptPath: path.join(here, "snapshot-subtree.browser.js"),
    failed: false,
    deadSteps: new Set(),
    unsharedRows: new Set(),
  };
  try {
    if (manifest) await runManifest(manifest, runtime);
    else await runSides(runtime);
  } finally {
    await runtime.pool.closeAll();
    await browser.close();
  }
  return runtime.failed;
}

async function main() {
  const options = parseArgs(process.argv.slice(2));
  const manifest = options.manifest ? loadManifest(options.manifest) : null;
  const recipes = manifest ? null : loadRecipes([options.prototype.actions, options.real.actions]);
  const playwright = resolvePlaywright(options, manifest && manifest.setup);
  fs.mkdirSync(options.out, { recursive: true });
  if (manifest) warnUnsetEnv(manifest);

  const setup = manifest && manifest.setup ? startSetup(manifest, options) : null;
  let failed = true;
  try {
    const problems = manifest ? applySetup(manifest, setup) : [];
    for (const problem of problems) console.error(problem);
    if (problems.length === 0) failed = await captureAll(playwright, options, manifest, recipes);
  } finally {
    if (setup && setup.teardown) stopSetup(setup);
  }
  process.exit(failed ? 1 : 0);
}

main().catch((error) => {
  console.error(firstLine(error));
  process.exit(1);
});
