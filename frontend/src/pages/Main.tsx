import { lazy, Suspense } from "react";
import type { Dashboard } from "../api";
import { Banner } from "../components/Banner";
import { Panel } from "../components/ui";
import { AlertsPanel } from "../panels/Alerts";
import { ClosedPanel } from "../panels/Closed";
import { ControlsPanel } from "../panels/Controls";
import { LessonsPanel } from "../panels/Lessons";
import { PlanPanel } from "../panels/Plan";
import { PositionsPanel } from "../panels/Positions";
import { ThinkingPanel } from "../panels/Thinking";

// The node graph and the chart are the heaviest parts: they load after the rest.
const FlowPanel = lazy(() => import("../panels/Flow"));
const EquityPanel = lazy(() => import("../panels/Equity"));

function Loading({ id, title, height }: { id: string; title: string; height: string }) {
  return (
    <Panel id={id} title={title}>
      <div className={`${height} animate-pulse rounded-xl bg-deep/60`} />
    </Panel>
  );
}

/**
 * The main view. On a phone the alerts, the plan of the day and the open positions come
 * first; on a wide screen the order of the roadmap (banner, alerts, flow, plan...).
 */
export function MainView({ data, onChanged }: { data: Dashboard; onChanged: () => void }) {
  return (
    <div className="flex flex-col gap-4 lg:grid lg:grid-cols-3 lg:items-start">
      <div className="order-4 lg:order-1 lg:col-span-3">
        <Banner status={data.status} onChanged={onChanged} />
      </div>
      <div className="order-1 empty:hidden lg:order-2 lg:col-span-3">
        <AlertsPanel alerts={data.alerts} onChanged={onChanged} />
      </div>
      <div className="order-5 lg:order-3 lg:col-span-3">
        <Suspense fallback={<Loading id="flujo" title="Cómo fluye la información" height="h-[360px] sm:h-[460px]" />}>
          <FlowPanel flow={data.flow} market={data.header.clock.market} />
        </Suspense>
      </div>
      <div className="order-2 lg:order-4 lg:col-span-2">
        <PlanPanel plan={data.plan} capital={data.header.capital_usd} onChanged={onChanged} />
      </div>
      <div className="order-6 lg:order-5 lg:col-span-1">
        <ThinkingPanel plan={data.plan} />
      </div>
      <div className="order-3 lg:order-6 lg:col-span-3">
        <PositionsPanel positions={data.positions} shadows={data.shadows} onChanged={onChanged} />
      </div>
      <div className="order-7 lg:order-7 lg:col-span-3">
        <ControlsPanel grid={data.controls} />
      </div>
      <div className="order-8 lg:order-8 lg:col-span-2">
        <Suspense fallback={<Loading id="curva" title="Curva de capital" height="h-64 sm:h-72" />}>
          <EquityPanel version={data.generated_at.slice(0, 10)} />
        </Suspense>
      </div>
      <div className="order-9 lg:order-9 lg:col-span-1">
        <ClosedPanel trades={data.closed} />
      </div>
      <div className="order-10 lg:order-10 lg:col-span-3">
        <LessonsPanel lessons={data.lessons} onChanged={onChanged} />
      </div>
    </div>
  );
}
