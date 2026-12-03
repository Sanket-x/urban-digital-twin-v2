# Field survey guide: turning synthetic demand into calibrated demand

The largest validity limitation of this project is that all traffic is synthetic (no public counts exist
for the study area). A small field survey by the team fixes the most important part of it. One trip can
yield three things:

1. classified vehicle counts at a few roads, used to check and scale the demand (GEH test in the app);
2. the real vehicle mix (two-wheelers, cars, autos, buses, trucks), which replaces the assumed shares;
3. travel times on 2-3 routes, which validate the simulated speeds.

Nothing in this guide is collected automatically. The data belongs to the team and must be reported as
collected, with its date, time, place and method.

## 1. Plan (about one day of effort for 3 people)

| Item | Suggestion |
|---|---|
| Count sites | 3-4 roads near Pari Chowk that are in the model, e.g. the three closure sites (`scenarios/incident_sites.yaml`) and one arterial. To find a road's id, click it in the Live Twin: the road panel shows the id. |
| Time slots | morning peak (08:30-09:30), midday (13:00-14:00), evening peak (17:30-18:30); weekday |
| Duration | 15 minutes per site and slot (count from video afterwards) |
| Direction | count one direction of travel at a time (SUMO edges are one-directional) |
| Travel-time runs | 2-3 fixed routes, 2 runs per slot, driven or ridden normally with a GPS logger app running |

## 2. Recording

* **Recording position.** Record from a safe public place (footpath, foot-over-bridge), never on the
  carriageway. Do not obstruct traffic.
* **Privacy.** Do not record faces or number plates in close-up, and do not publish raw videos. Only the
  counts leave the phone.
* **Metadata.** Note the date, start and end time, exact position (a map pin) and direction for every
  video.
* **Free tools.** Use the phone camera for video, any free GPS logger that exports GPX or CSV for the
  travel-time runs, and a spreadsheet for counting with tally marks per vehicle type.

## 3. Counting from video

For each 15-minute video count, per vehicle type: two-wheeler, car (including taxis and SUVs),
auto/e-rickshaw, bus, truck/LCV. Count vehicles **crossing a line** you choose (for example, a pole).
For checking, two people count the same 5 minutes independently; if the totals differ by more than 5 %,
recount.

## 4. Entering the counts

Download the template from **Data & Platform → template** (`edge,begin_s,end_s,count`).

* `edge` is the road id from the Live Twin.
* `begin_s` and `end_s` are seconds from the **start of the simulated run** you compare with. For a
  Traffic-Day run (clock starts at 00:00), 08:30-08:45 is `30600,31500`.
* `count` is all vehicle types together.

Keep the per-type counts in your own spreadsheet. The type shares go into `config/default.yaml →
vehicle_mix.india_mixed`, as fractions of the total over all sites and slots.

## 5. Calibration steps

1. **Mix.** Update `vehicle_mix.india_mixed` with your measured shares, then re-run E0b
   (`python cli.py experiment mixed-sweep`). Set `traffic_day.peak_vph.india_mixed` by the same rule
   (about 10 % below breakdown onset).
2. **Daily curve.** If you counted several slots, adjust the hourly multipliers in `traffic_day.weekday`
   so their ratios match your counts. Keep the shape smooth between the slots you did not count, and
   document which hours are measured and which are interpolated.
3. **Daily simulation.** Record a new 24-hour day:
   `python cli.py run --scenario-json scenarios/showcase/day24_mixed.json --trajectories`.
4. **GEH check.** In **Data & Platform**, choose that run, paste your counts and press Check. The usual
   target is GEH < 5 for at least 85 % of counts. Use the suggested demand scale to adjust
   `peak_vph`, then repeat steps 3 and 4.
5. **Travel times.** Compare your GPS travel times with **When to leave?** on the calibrated run for the
   same route and departure time. Report the difference (mean absolute percentage error).

## 6. Reporting honestly

Report the number of sites, slots and minutes counted, and the GEH pass rate before and after
calibration. State that a few hours of counts on one day calibrate the totals and the mix, not the full
origin-destination pattern, which stays synthetic. The ML models and experiment results should then be
re-run on the calibrated demand; they keep their method but get new numbers.
