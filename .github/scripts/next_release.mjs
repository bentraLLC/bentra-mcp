// The next version and its notes, from the last v* tag and the Conventional Commits since it
// (.releaserc.json). semantic-release only computes here (dry run): release.yml tags the commit
// at the end, after every gate passed, so a failed run leaves no tag and the next run computes the
// same version. Writes release/version/last_version to $GITHUB_OUTPUT and the notes to argv[2].
import { appendFileSync, writeFileSync } from "node:fs";
import semanticRelease from "semantic-release";

const [notesFile] = process.argv.slice(2);
const output = (key, value) => appendFileSync(process.env.GITHUB_OUTPUT, `${key}=${value}\n`);

const result = await semanticRelease({ dryRun: true }, { stdout: process.stderr, stderr: process.stderr });
if (!result || !result.nextRelease) {
  output("release", "false");
  console.log("No release: no feat/fix/perf or breaking commit since the last tag (or main moved).");
} else {
  const { version, notes } = result.nextRelease;
  writeFileSync(notesFile, notes ?? "");
  output("release", "true");
  output("version", version);
  output("last_version", result.lastRelease?.version ?? "none");
  console.log(`Next release: v${version} (last: v${result.lastRelease?.version ?? "none"})`);
}
