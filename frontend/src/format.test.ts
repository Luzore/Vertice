import { describe, expect, it } from "vitest";
import * as f from "./format";

describe("numbers", () => {
  it("writes money with a real minus sign and two decimals", () => {
    expect(f.money(1234.5)).toBe("$1,234.50");
    expect(f.money(-18.7)).toBe("−$18.70");
    expect(f.signedMoney(20)).toBe("+$20.00");
    expect(f.money(null)).toBe("—");
  });

  it("writes prices without a dollar sign, so presentation mode can keep them", () => {
    expect(f.price(48.3)).toBe("48.30");
    expect(f.price(1250)).toBe("1,250.00");
  });

  it("writes percentages and R with their sign", () => {
    expect(f.pct(4)).toBe("+4.0%");
    expect(f.pct(-1.96, 2)).toBe("−1.96%");
    expect(f.r(1.18)).toBe("+1.18R");
    expect(f.r(-1.06)).toBe("−1.06R");
  });

  it("colors gains and losses", () => {
    expect(f.tone(3)).toBe("text-gain");
    expect(f.tone(-3)).toBe("text-loss");
    expect(f.tone(0)).toBe("text-soft");
  });
});

describe("presentation mode", () => {
  it("blanks every amount and every number of shares in free text", () => {
    expect(f.maskText("Vendí 4 a $53.40 (objetivo)")).toBe("Vendí 4 a ••• (objetivo)");
    expect(f.maskText("efectivo $491.00; tamaño de 17 acciones")).toBe("efectivo •••; tamaño de ••• acciones");
    expect(f.maskText("riesgo −$1,234.56 en 1 acción")).toBe("riesgo ••• en ••• acción");
    // Percentages, R and plain prices stay: they say nothing about the size of the account.
    expect(f.maskText("abrió 2.6 ATR arriba, +1.5R, 55% de las acciones cotiza")).toBe(
      "abrió 2.6 ATR arriba, +1.5R, 55% de las acciones cotiza",
    );
  });
});
