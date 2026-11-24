// Capital curve: the real account, the system (real + shadows) and SPY, rebased to 100.
import { ColorType, LineSeries, createChart, createSeriesMarkers, type SeriesMarker, type Time } from "lightweight-charts";
import { useEffect, useRef } from "react";
import { api } from "../api";
import { useFetch } from "../live";
import { Empty, Panel } from "../components/ui";

const COLORS = { real: "#6ea8ff", system: "#f6c453", spy: "#a9b8d6" };

export default function EquityPanel({ version }: { version: string }) {
  const { data, error } = useFetch(() => api.equity(), [version]);
  const container = useRef<HTMLDivElement>(null);
  const points = data?.series ?? [];

  useEffect(() => {
    const element = container.current;
    if (!element || points.length === 0) return;
    const chart = createChart(element, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#a9b8d6", fontFamily: "IBM Plex Mono, monospace", fontSize: 11 },
      grid: { vertLines: { color: "#1a2742" }, horzLines: { color: "#1a2742" } },
      rightPriceScale: { borderColor: "#233352" },
      timeScale: { borderColor: "#233352" },
      handleScroll: false,
      handleScale: false,
    });
    const line = (key: "real" | "system" | "spy", title: string) => {
      const series = chart.addSeries(LineSeries, { color: COLORS[key], lineWidth: key === "real" ? 2 : 1, title, priceLineVisible: false, lastValueVisible: true });
      series.setData(points.filter((p) => p[key] != null).map((p) => ({ time: p.day as Time, value: p[key] as number })));
      return series;
    };
    const real = line("real", "Tu cuenta");
    line("system", "Sistema");
    line("spy", "SPY");
    const days = new Set(points.filter((p) => p.real != null).map((p) => p.day));
    const markers: SeriesMarker<Time>[] = (data?.marks ?? [])
      .filter((mark) => days.has(mark.day))
      .sort((a, b) => a.day.localeCompare(b.day))
      .map((mark) => ({
        time: mark.day as Time,
        position: mark.side === "buy" ? "belowBar" : "aboveBar",
        color: mark.side === "buy" ? "#6ea8ff" : mark.gain ? "#3ddc97" : "#ff6b7a",
        shape: mark.side === "buy" ? "arrowUp" : "arrowDown",
        text: mark.ticker,
      }));
    createSeriesMarkers(real, markers);
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [points, data?.marks]);

  return (
    <Panel
      id="curva"
      title="Curva de capital"
      hint="Normalizada a 100 el primer día. Flechas azules: compras; verdes y rojas: ventas con ganancia o pérdida."
      aside={
        <span className="flex flex-wrap items-center gap-3 text-[12px]">
          <span style={{ color: COLORS.real }}>— Tu cuenta</span>
          <span style={{ color: COLORS.system }}>— Sistema (reales + sombras)</span>
          <span style={{ color: COLORS.spy }}>— SPY</span>
        </span>
      }
    >
      {error ? <Empty>No se pudo leer la curva: {error}</Empty> : points.length === 0 ? <Empty>La curva empieza con el primer cierre del día registrado.</Empty> : <div ref={container} className="h-64 sm:h-72" />}
    </Panel>
  );
}
