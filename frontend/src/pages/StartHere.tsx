import { ArrowRight, Clapperboard, Columns2, FlaskConical, Radio, Waves } from "lucide-react";
import { Link } from "react-router-dom";
import { Card } from "../components/ui";
import { STATIC, type City } from "../lib/api";

export default function StartHere({ city, cities, onSwitch }: {
  city: City;
  cities: City[];
  onSwitch: (id: string) => void;
}) {
  const measured = cities.find((candidate) => candidate.has_real_data);
  const simulation = city.simulation_ready ? city : cities.find((candidate) => candidate.simulation_ready);
  const tools = [
    measured && {
      icon: Radio, tone: "text-emerald-300", source: "Measured traffic", title: "See what happened",
      body: "Open a saved Madrid example. At 08:30, see what a detector measured and switch between the 15- and 30-minute forecasts.",
      to: "/real?example=1", target: measured.id, action: "Open forecast example",
    },
    simulation && {
      icon: Waves, tone: "text-cyan-300", source: "SUMO simulation", title: "Watch a road closure",
      body: "Play a recorded run and drag the timeline to see where traffic slows as the closure begins.",
      to: "/live", target: simulation.id, action: "Open traffic replay",
    },
    simulation && {
      icon: Columns2, tone: "text-violet-300", source: "SUMO simulation", title: "Compare two outcomes",
      body: "Replay two runs together. Compare delay and trips that finished, and check that the baseline uses the same demand and seed.",
      to: "/compare?example=1", target: simulation.id, action: "Compare saved runs",
    },
  ].filter((tool) => tool !== undefined);

  return (
    <div className="mx-auto max-w-6xl px-5 py-10 sm:px-8 lg:py-14">
      <h1 className="max-w-3xl text-4xl font-bold tracking-tight text-white sm:text-5xl">Explore the traffic twin</h1>
      <p className="mt-4 max-w-2xl leading-relaxed text-slate-300">
        Explore Madrid’s measured traffic, replay a simulated closure, or compare what happens when a traffic plan changes.
      </p>
      <div className="mt-8 grid gap-4 xl:grid-cols-3">
        {tools.map(({ icon: Icon, tone, source, title, body, to, target, action }) => (
          <Card key={to} className="flex flex-col p-6">
            <Icon className={tone} size={26} aria-hidden />
            <p className={`mt-4 text-xs font-semibold ${tone}`}>{source}</p>
            <h2 className="mt-1 text-xl font-semibold text-white">{title}</h2>
            <p className="mt-2 flex-1 text-sm leading-relaxed text-slate-300">{body}</p>
            <Link to={to} onClick={() => onSwitch(target)}
              className={`mt-5 inline-flex w-fit items-center gap-2 rounded-lg border border-white/15 px-3 py-2 text-sm font-semibold hover:bg-white/10 ${tone}`}>
              {action} <ArrowRight size={16} />
            </Link>
          </Card>
        ))}
      </div>
      {simulation && (
        <div className="mt-7 flex flex-wrap gap-x-5 gap-y-3 text-sm">
          <Link to="/demo" onClick={() => onSwitch(simulation.id)} className="inline-flex items-center gap-2 text-slate-200 hover:text-white hover:underline">
            <Clapperboard size={16} /> Watch the guided tour
          </Link>
          {!STATIC && (
            <Link to="/lab" onClick={() => onSwitch(simulation.id)} className="inline-flex items-center gap-2 text-slate-200 hover:text-white hover:underline">
              <FlaskConical size={16} /> Build your own scenario
            </Link>
          )}
        </div>
      )}
      {measured && (
        <section className="mt-9 border-t border-white/10 pt-6" aria-labelledby="read-results">
          <h2 id="read-results" className="text-lg font-semibold text-white">How to read the results</h2>
          <p className="mt-2 max-w-3xl text-sm leading-relaxed text-slate-300">
            The forecast predicts the next reading from a real detector. The simulation generates traffic from a road map, estimated demand and signal settings.
            Madrid’s simulated intervention results are indicative because the model is still below its road-count validation target.
            Greater Noida uses synthetic traffic demand on a real road map.
          </p>
        </section>
      )}
    </div>
  );
}
