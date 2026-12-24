import { describe, expect, it } from "vitest";
import { bytes, dateTime, duration, joinPath, parentPath, percent } from "./format";
import { translate } from "./i18n";
import { hasRole } from "./api";

describe("format", () => {
  it("formats bytes", () => {
    expect(bytes(0)).toBe("0 B");
    expect(bytes(1536)).toBe("1.5 KiB");
    expect(bytes(5 * 1024 ** 3)).toBe("5.0 GiB");
    expect(bytes(null)).toBe("–");
  });
  it("formats durations", () => {
    expect(duration(59)).toBe("0m 59s");
    expect(duration(3700)).toBe("1h 1m");
    expect(duration(90000)).toBe("1d 1h 0m");
    expect(duration(null)).toBe("–");
  });
  it("formats dates in Europe/Berlin", () => {
    expect(dateTime(1767225600, "Europe/Berlin")).toContain("01.01.26");
    expect(dateTime(null)).toBe("–");
  });
  it("formats percent", () => {
    expect(percent(12.345)).toBe("12.3 %");
  });
  it("paths", () => {
    expect(joinPath("", "a")).toBe("a");
    expect(joinPath("a/b", "c")).toBe("a/b/c");
    expect(parentPath("a/b/c")).toBe("a/b");
    expect(parentPath("a")).toBe("");
  });
});

describe("i18n", () => {
  it("falls back to German source text", () => {
    expect(translate("de", "Server starten")).toBe("Server starten");
    expect(translate("en", "Server starten")).toBe("Start server");
    expect(translate("en", "Unübersetzter Text")).toBe("Unübersetzter Text");
  });
});

describe("roles", () => {
  it("compares ranks", () => {
    expect(hasRole("admin", "moderator")).toBe(true);
    expect(hasRole("observer", "moderator")).toBe(false);
    expect(hasRole(undefined, "observer")).toBe(false);
  });
});
