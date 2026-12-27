import { fileURLToPath, pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

const VIEWPORT_HEIGHT = 900;
const SCOPE_TIMEOUT_MS = 5000;

function parseOptions() {
  const { positionals, values } = parseArgs({
    allowPositionals: true,
    options: {
      scope: { type: "string" },
      viewports: { type: "string", default: "320,1440" },
      themes: { type: "string", default: "light" },
      "storage-state": { type: "string" },
    },
  });

  const [input] = positionals;
  if (!input || positionals.length !== 1) {
    throw new Error("Expected one URL or HTML file");
  }

  const widths = values.viewports.split(",").map(Number);
  if (widths.some(width => !Number.isInteger(width) || width < 1)) {
    throw new Error("Invalid viewport");
  }

  const themes = values.themes.split(",");
  if (themes.some(theme => !["light", "dark"].includes(theme))) {
    throw new Error("Invalid theme");
  }

  if (values.scope?.trim() === "") {
    throw new Error("Empty scope");
  }

  const isUrl = /^(https?:|file:)\/\//i.test(input);
  return {
    url: isUrl ? input : pathToFileURL(input).href,
    widths,
    themes,
    scope: values.scope,
    storageState: values["storage-state"],
  };
}

// Playwright runs these functions in the page, without access to Node's scope.
function hasVisibleMatch(selector) {
  const matches = document.querySelectorAll(selector);
  return Array.from(matches).some(element => element.checkVisibility());
}

async function runAxe(scope) {
  const context = scope ? Array.from(document.querySelectorAll(scope)) : document;
  const { passes, violations } = await axe.run(context, {
    runOnly: {
      type: "tag",
      values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
    },
    rules: { "target-size": { enabled: true } },
    iframes: false,
  });

  if (!passes.length && !violations.length) {
    throw new Error("No checks completed");
  }

  const findings = [];
  for (const rule of violations) {
    for (const node of rule.nodes) {
      findings.push(`${rule.id} ${node.target.join(" ")} ${rule.help}`);
    }
  }
  return findings;
}

function withoutHash(url) {
  return new URL(url).href.split("#")[0];
}

async function loadPage(page, { url, scope }) {
  const response = await page.goto(url);
  if (!response?.ok()) {
    throw new Error(`Navigation failed, HTTP ${response?.status()}`);
  }
  if (withoutHash(page.url()) !== withoutHash(url)) {
    throw new Error("Unexpected redirect");
  }

  await page.waitForFunction(hasVisibleMatch, scope ?? "body", {
    timeout: SCOPE_TIMEOUT_MS,
  });
  await page.evaluate(() => document.fonts.ready);
}

async function auditPage(browser, options) {
  const { width, theme, storageState, axePath, scope } = options;
  const page = await browser.newPage({
    viewport: { width, height: VIEWPORT_HEIGHT },
    colorScheme: theme,
    storageState,
    bypassCSP: true,
  });

  try {
    await loadPage(page, options);
    await page.addScriptTag({ path: axePath });
    const findings = await page.evaluate(runAxe, scope);
    return findings.map(finding => `${width} ${theme} ${finding}`);
  } finally {
    await page.close();
  }
}

async function audit(options) {
  const { chromium } = await import("playwright-core");
  const axePath = fileURLToPath(import.meta.resolve("axe-core/axe.min.js"));
  const browser = await chromium.launch({ executablePath: process.env.UX_AUDIT_BROWSER });
  const violations = [];

  try {
    for (const width of options.widths) {
      for (const theme of options.themes) {
        const findings = await auditPage(browser, { ...options, width, theme, axePath });
        violations.push(...findings);
      }
    }
    return violations;
  } finally {
    await browser.close();
  }
}

try {
  const violations = await audit(parseOptions());
  if (violations.length) {
    throw new Error(violations.join("\n"));
  }
  console.log("PASS");
} catch (error) {
  console.error("FAIL", error.message);
  process.exitCode = 1;
}
