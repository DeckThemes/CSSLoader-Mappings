// Usage: node cdp-eval.mjs <debugger-port> <tab-title> <js-file> [out-file]
// Evaluates the JS file in the named CEF tab and prints (or writes) the result value.
import { readFileSync, writeFileSync } from "node:fs";

const [port, title, jsFile, outFile] = process.argv.slice(2);
const targets = await (await fetch(`http://localhost:${port}/json`)).json();
const target = targets.find((t) => t.title === title);
if (!target) {
  console.error(`No tab titled ${title}. Tabs: ${targets.map((t) => t.title).join(", ")}`);
  process.exit(1);
}

const wsUrl = target.webSocketDebuggerUrl.replace(/localhost:\d+/, `localhost:${port}`);
const ws = new WebSocket(wsUrl);
await new Promise((resolve, reject) => {
  ws.onopen = resolve;
  ws.onerror = reject;
});

const expression = readFileSync(jsFile, "utf8");
ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { expression, returnByValue: true, awaitPromise: true } }));

const reply = await new Promise((resolve) => {
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.id === 1) resolve(msg);
  };
});
ws.close();

if (reply.error || reply.result?.exceptionDetails) {
  console.error(JSON.stringify(reply.error || reply.result.exceptionDetails, null, 2));
  process.exit(1);
}

const value = reply.result.result.value;
const text = typeof value === "string" ? value : JSON.stringify(value, null, 2);
if (outFile) {
  writeFileSync(outFile, text);
  console.log(`wrote ${text.length} bytes to ${outFile}`);
} else {
  console.log(text);
}
