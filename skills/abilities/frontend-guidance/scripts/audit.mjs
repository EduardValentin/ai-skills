import { parseArgs } from "node:util";
import { pathToFileURL } from "node:url";
import { createRequire } from "node:module";

async function audit() {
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
  if (!input || positionals.length !== 1) throw Error("Expected one URL or HTML file");
  const url = /^(https?:|file:)\/\//i.test(input) ? input : pathToFileURL(input).href;
  const widths = values.viewports.split(",").map(Number);
  const themes = values.themes.split(",");
  if (widths.some(w => !Number.isInteger(w) || w < 1)) throw Error("Invalid viewport");
  if (themes.some(t => !["light", "dark"].includes(t))) throw Error("Invalid theme");
  if (values.scope?.trim() === "") throw Error("Empty scope");

  const { chromium } = await import("playwright-core");
  const axe = createRequire(import.meta.url).resolve("axe-core/axe.min.js");
  const browser = await chromium.launch({ executablePath: process.env.UX_AUDIT_BROWSER });
  try {
    const failures = [];
    for (const width of widths) {
      for (const colorScheme of themes) {
        const page = await browser.newPage({
          viewport: { width, height: 900 }, colorScheme,
          storageState: values["storage-state"], bypassCSP: true,
        });
        const response = await page.goto(url);
        if (!response?.ok()) throw Error("Navigation failed, HTTP " + response?.status());
        if (page.url().split("#")[0] !== new URL(url).href.split("#")[0]) throw Error("Unexpected redirect");
        await page.waitForFunction(selector =>
          Array.from(document.querySelectorAll(selector)).some(element => element.checkVisibility()),
          values.scope ?? "body", { timeout: 5000 });
        await page.evaluate(() => document.fonts.ready);
        await page.addScriptTag({ path: axe });
        const findings = await page.evaluate(async scope => {
          const context = scope ? Array.from(document.querySelectorAll(scope)) : document;
          const result = await axe.run(context, {
            runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] },
            rules: { "target-size": { enabled: true } },
            iframes: false,
          });
          if (!result.passes.length && !result.violations.length) throw Error("No checks completed");
          return result.violations.flatMap(rule =>
            rule.nodes.map(node => [rule.id, node.target.join(" "), rule.help].join(" ")));
        }, values.scope);
        for (const finding of findings) failures.push([width, colorScheme, finding].join(" "));
        await page.close();
      }
    }
    if (failures.length) throw Error(failures.join("\n"));
  } finally {
    await browser.close();
  }
}

try {
  await audit();
  console.log("PASS");
} catch (error) {
  console.error("FAIL", error.message);
  process.exitCode = 1;
}
