# Madrid calibration and independent road validation

19 November 2026

## Independent road test

The frozen three-seed candidate was tested on one additional directed road segment, the **northbound M-30 mainline-to-service-road transfer** near Ramón y Cajal. Madrid's station guide identifies `PM20394` as an exterior carriageway transfer from the mainline to a service road. The corresponding SUMO connector, `4297457`, is one lane and lies 1.03 m from the reported position. The other nearby edge continues along the mainline. The frozen candidate and original threshold preceded this score, and this detector and its source OSM way were excluded from the fitted and previously scored road sets. [Madrid station guide](https://datos.madrid.es/FWProjects/egob/Catalogo/Transporte/Trafico/Ficheros/ManualVisualizaci%C3%B3nUbicaci%C3%B3nDispositivos.pdf) · [Road match and frozen inputs](archive_road_validation/transfer_protocol.json)

The official April–October CSV archives contain **24 valid, complete 08:00–09:00 weekday mornings** at this detector. The median was **950.125 vehicles per hour**. The comparison uses the existing typical-hour simulated flows. No simulation was refit to this road's measurements.

| Seed | Observed vehicles/hour | Simulated vehicles/hour | GEH | Result |
|---|---:|---:|---:|---|
| 1 | 950.125 | 137 | 34.88 | Fail |
| 2 | 950.125 | 126 | 35.53 | Fail |
| 3 | 950.125 | 131 | 35.23 | Fail |

The 19 complete mornings after the April–July calibration period had a median of 916.75 vehicles per hour. All three seeds still failed with GEH between 33.97 and 34.63. [Observed mornings](archive_road_validation/transfer_mornings.csv) · [Per-seed scores](archive_road_validation/transfer_evidence.json)

The frozen route list assigned 195 departures with this transfer in the evaluation hour and 58 in the preceding warm-up hour. The low simulated flow therefore reflects under-allocation to this movement in the scheduled route list as well as any losses from congestion. These counts are diagnostic evidence from the fixed inputs.

The raw-archive screen mapped 186 nearby detectors and found eight unused candidates. Two matched under the initial geometry and direction rules, with five and zero complete mornings across the seven available months. The city code resolved one further candidate. A second coded transfer could not be confirmed because SUMO had clipped away its upstream approach. The original benchmark still requires **29 of 33 roads at GEH below 5 and zero collisions on every seed**. The frozen model passes 14 on each of its three original seeds. A larger independent road set is still needed. The city's archive lists observations through October 2026. [Station screen](archive_road_validation/station_screen.csv) · [Archive coverage](archive_road_validation/all_archive_evidence.json) · [Official archive](https://datos.madrid.es/dataset/208627-0-transporte-ptomedida-historico)

## Calibration and insertion tests

I traced the four explicit calibration detector movements from the scheduled routes to the seed-1 vehicle replay. Scheduled departures and recorded detector-hour crossings refer to different events. The middle two columns follow the scheduled 08:00–09:00 group until the simulation ends.

| Detector | Scheduled via movement | Entered network | Reached movement | Recorded crossings 08:00–09:00 | Observed vehicles/hour |
|---|---:|---:|---:|---:|---:|
| 5592 | 578 | 503 | 450 | 430 | 587.25 |
| 11350 | 457 | 396 | 336 | 320 | 475.625 |
| 4626 | 95 | 95 | 95 | 94 | 122.625 |
| 5545, Alberto Alcocer to Paseo de La Habana | 355 | 179 | 56 | 48 | 401.75 |

For detector 5545, almost half of the scheduled group never entered, and another 123 entered but did not reach the movement by the end. This identifies both entry and downstream delivery problems in the model. [Movement delivery evidence](calibration_evidence/movement_delivery.csv)

I tested SUMO's alternate insertion scheduler, which continues attempting insertions after an initial failure at an edge in the same time step. In seed 1 it reproduced the frozen flow at all 1,339 recorded edges. Both cases had 4,834 waiting to enter, 134 teleports, zero collisions, 87 of 131 calibration roads and 14 of 33 validation roads passing. [SUMO vehicle insertion documentation](https://sumo.dlr.de/userdoc/Simulation/VehicleInsertion.html) · [Scheduler trial](insertion_retry/evidence.json)

A second trial used route-aware lane selection on the two queued approaches shorter than 15 m. Missed entries fell from 4,834 to 4,034 and the repeated 33-road comparison went from 14 to 16 passing roads. Teleports rose from 134 to 253 and passing calibration roads fell from 87 to 80, so the trial failed the advancement rule registered before the run. [Short-entry trial](short_entry_validation/evidence.json)

The map audit found lane-count tags at several junctions and no explicit priority tags on the eight studied merge nodes. Madrid's public signal-head file provides geometry and hardware metadata. The city describes adjusting cycles, green splits and offsets as conditions change, and the published outage feed records incident status. The available data did not supply controller timings or complete turning or route volumes at the flagged junctions. [Junction metadata](calibration_evidence/audit.json) · [Signal inventory](https://datos.madrid.es/dataset/207240-0-trafico-cabezas-semaforos) · [Signal operations](https://datos.madrid.es/dataset/202974-0-trafico-semaforos) · [Municipal methodology](https://transparencia.madrid.es/UnidadesDescentralizadas/UDCMovilidadTransportes/MOVILIDAD/DGGVC/Transparencia/Trafico/InformeMetodologico.pdf)

The approach audit found an explicit forward-facing stop node on Plaza República del Salvador, around 8 m before its merge onto Calle de Serrano. The patch gives Serrano priority and requires the Plaza approach to stop. The network comparison verified changes only to that junction and two connection records. Road geometry, lane count, available connections, routes and signal timings were preserved. The sign evidence comes from the archived map extract. [Map node](https://www.openstreetmap.org/node/12297828078) · [Verified patch](stop_sign_validation/protocol.json)

The corrected seed-1 simulation had **126 teleports versus 134**, **4,819 vehicles waiting versus 4,834**, and zero collisions. Both cases passed 87 of 131 calibration roads and 14 of 33 original validation roads. This records a supported correction to one junction and a small improvement in the insertion diagnostics. [Priority trial](stop_sign_validation/evidence.json)

The city also publishes a coordinate-based sign inventory that could support a stop and yield check. The field definitions and example records were available. Downloading the full file and retrieving the relevant filtered records were blocked in this session. [Municipal road-sign inventory](https://datos.madrid.es/dataset/300273-0-senales-verticales/downloads)

## Reproduction

```powershell
.venv/Scripts/python.exe scripts/madrid_archive_road_validation.py
.venv/Scripts/python.exe scripts/madrid_archive_history.py
.venv/Scripts/python.exe scripts/madrid_transfer_road_validation.py
.venv/Scripts/python.exe scripts/madrid_calibration_evidence.py
.venv/Scripts/python.exe scripts/madrid_insertion_retry.py
.venv/Scripts/python.exe scripts/madrid_short_entry_validation.py
.venv/Scripts/python.exe scripts/madrid_stop_sign_validation.py
```
