// Renders one timeline: node render.mjs <timeline.json> <public dir> <out.mp4>
// Prints one JSON line of progress per 10%, and the output's path when done.
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

const [timelinePath, publicDir, out] = process.argv.slice(2);
if (!timelinePath || !publicDir || !out) {
  console.error("usage: node render.mjs <timeline.json> <public dir> <out.mp4>");
  process.exit(2);
}
const here = path.dirname(fileURLToPath(import.meta.url));
const inputProps = JSON.parse(readFileSync(timelinePath, "utf8"));
const serveUrl = await bundle({
  entryPoint: path.join(here, "src", "index.ts"),
  publicDir: path.resolve(publicDir),
});
const composition = await selectComposition({ serveUrl, id: "Ad", inputProps });
let reported = -1;
await renderMedia({
  composition,
  serveUrl,
  codec: "h264",
  outputLocation: path.resolve(out),
  inputProps,
  audioCodec: "aac",
  crf: 20,
  onProgress: ({ progress }) => {
    const tenth = Math.floor(progress * 10);
    if (tenth > reported) {
      reported = tenth;
      console.log(JSON.stringify({ progress: tenth / 10 }));
    }
  },
});
console.log(JSON.stringify({ done: path.resolve(out) }));
