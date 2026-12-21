import { describe, expect, it } from "vitest";
import { describeRelease } from "./release";

const NEW = "9ff79be63ca34d4d8fd0ea92aa6adae4001a94f4";
const OLD = "f9d60172008e92528344c35a293419f535cb1d2a";

describe("describeRelease", () => {
  it("names the release and the one build when web and API agree", () => {
    expect(
      describeRelease({ web: NEW, api: { version: "0.17.0", build: NEW } }),
    ).toEqual({ text: "v0.17.0 · 9ff79be", mismatch: false });
  });

  it("shows both builds, flagged, when they differ: a half-rolled deploy", () => {
    expect(
      describeRelease({ web: OLD, api: { version: "0.17.0", build: NEW } }),
    ).toEqual({
      text: "v0.17.0 · API 9ff79be · web f9d6017",
      mismatch: true,
    });
  });

  it("shows what it has when only the API answers", () => {
    expect(
      describeRelease({
        web: null,
        api: { version: "0.17.0", build: NEW },
      }),
    ).toEqual({ text: "v0.17.0 · API 9ff79be", mismatch: false });
  });

  it("shows what it has when only the web build answers", () => {
    expect(describeRelease({ web: OLD, api: null })).toEqual({
      text: "web f9d6017",
      mismatch: false,
    });
  });

  it("says nothing when neither answers", () => {
    expect(describeRelease({ web: null, api: null })).toBeNull();
  });

  it("does not call an unknown build a mismatch", () => {
    // A local build has no commit baked in; two unknowns agree, and one
    // unknown against a real commit is missing information, not a mismatch.
    expect(
      describeRelease({
        web: "unknown",
        api: { version: "0.17.0", build: "unknown" },
      }),
    ).toEqual({ text: "v0.17.0 · unknown", mismatch: false });
    expect(
      describeRelease({
        web: "unknown",
        api: { version: "0.17.0", build: NEW },
      }),
    ).toEqual({ text: "v0.17.0 · API 9ff79be · web unknown", mismatch: false });
  });
});
