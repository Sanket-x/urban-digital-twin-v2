import { afterEach, describe, expect, it } from "vitest";
import { esc, fmtNum, numberLocale, pct, setNumberLocale } from "./util";

afterEach(() => setNumberLocale("India"));

describe("fmtNum", () => {
  it("uses Indian digit grouping for India and for an unknown country", () => {
    setNumberLocale("India");
    expect(fmtNum(151257)).toBe("1,51,257");
    setNumberLocale(undefined);
    expect(numberLocale()).toBe("en-IN");
  });

  it("uses thousands grouping elsewhere", () => {
    setNumberLocale("Spain");
    expect(fmtNum(-151257)).toBe("-151,257");
    expect(fmtNum(1234.56)).toBe("1,235");
  });

  it("rounds small values to the given digits and marks missing values", () => {
    expect(fmtNum(3.14159, 2)).toBe("3.14");
    expect(fmtNum(null)).toBe("–");
    expect(fmtNum(Number.NaN)).toBe("–");
    expect(fmtNum("12")).toBe("–");
  });
});

describe("esc", () => {
  it("escapes HTML in names from data files", () => {
    expect(esc(`<img src=x onerror="a('b')">&`)).toBe("&lt;img src=x onerror=&quot;a(&#39;b&#39;)&quot;&gt;&amp;");
    expect(esc(null)).toBe("");
  });
});

describe("pct", () => {
  it("signs positive changes", () => {
    expect(pct(12.34)).toBe("+12.3%");
    expect(pct(-5)).toBe("-5.0%");
    expect(pct(null)).toBe("–");
  });
});
