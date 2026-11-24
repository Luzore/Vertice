// Daily and five-minute candles of one ticker, with the entry, stop and targets of its
// latest idea.
import { CandlestickSeries, ColorType, LineStyle, createChart, type Time } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type Candle, type ChartData } from "../api";
import { useFetch } from "../live";
import * as f from "../format";
import { Price } from "../privacy";
import { Button, Empty, Panel, Pill } from "../components/ui";

function Candles({ candles, levels }: { candles: Candle[]; levels: ChartData["levels"] }) {
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = container.current;
    if (!element || candles.length === 0) return;
    const chart = createChart(element, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#a9b8d6", fontFamily: "IBM Plex Mono, monospace", fontSize: 11 },
      grid: { vertLines: { color: "#1a2742" }, horzLines: { color: "#1a2742" } },
      rightPriceScale: { borderColor: "#233352" },
      timeScale: { borderColor: "#233352", timeVisible: typeof candles[0].time === "number" },
    });
    const series = chart.addSeries(CandlestickSeries, {
      upColor: "#3ddc97",
      downColor: "#ff6b7a",
      borderVisible: false,
      wickUpColor: "#3ddc97",
      wickDownColor: "#ff6b7a",
    });
    series.setData(candles.map((c) => ({ time: c.time as Time, open: c.open, high: c.high, low: c.low, close: c.close })));
    if (levels) {
      const line = (price: number | null, title: string, color: string, style = LineStyle.Dashed) => {
        if (price != null) series.createPriceLine({ price, color, lineWidth: 1, lineStyle: style, axisLabelVisible: true, title });
      };
      line(levels.entry_min, "entrada", "#6ea8ff");
      line(levels.entry_max, "entrada", "#6ea8ff");
      line(levels.no_chase_above, "no perseguir", "#7486a8", LineStyle.Dotted);
      line(levels.stop, "stop", "#ff6b7a", LineStyle.Solid);
      (levels.targets ?? []).forEach((target, index) => line(target, `objetivo ${index + 1}`, "#3ddc97"));
    }
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [candles, levels]);
  return <div ref={container} className="h-[380px] sm:h-[460px]" />;
}

export default function TickerPage() {
  const { ticker = "" } = useParams();
  const [frame, setFrame] = useState<"daily" | "intraday">("daily");
  const { data, error, loading } = useFetch(() => api.chart(ticker), [ticker]);
  const candles = frame === "daily" ? (data?.daily ?? []) : (data?.intraday ?? []);
  return (
    <Panel
      id="grafica"
      title={`${ticker.toUpperCase()}${data?.name ? ` · ${data.name}` : ""}`}
      hint={data?.levels ? `Niveles de la idea del ${f.dateLabel(data.levels.plan_date)} (${f.verdictLabel(data.levels.verdict)})` : "Sin idea con niveles para este ticker"}
      aside={
        <>
          <Button variant={frame === "daily" ? "primary" : "ghost"} onClick={() => setFrame("daily")}>
            Diario
          </Button>
          <Button variant={frame === "intraday" ? "primary" : "ghost"} onClick={() => setFrame("intraday")}>
            5 min
          </Button>
          <Link to="/" className="text-soft hover:text-text">
            Volver
          </Link>
        </>
      }
    >
      {loading ? (
        <div className="h-[380px] animate-pulse rounded-xl bg-deep/60" />
      ) : error ? (
        <Empty>{error}</Empty>
      ) : candles.length === 0 ? (
        <Empty>{frame === "intraday" ? "Sin velas de 5 minutos guardadas para este ticker (se descargan para finalistas y posiciones)." : "Sin barras diarias."}</Empty>
      ) : (
        <Candles candles={candles} levels={data?.levels ?? null} />
      )}
      {data?.levels ? (
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-[13px] text-soft">
          <span>
            Entrada <Price value={data.levels.entry_min} />–<Price value={data.levels.entry_max} />
          </span>
          <span>
            Stop <Price value={data.levels.stop} className="text-loss" />
          </span>
          <span>
            Objetivos{" "}
            {(data.levels.targets ?? []).map((t) => (
              <Price key={t} value={t} className="mr-1.5 text-gain" />
            ))}
          </span>
          <Pill>{f.verdictLabel(data.levels.verdict)}</Pill>
        </div>
      ) : null}
    </Panel>
  );
}
