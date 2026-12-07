# Date-palm farm polygons for the satellite check

The polygons are in `eval/et_validation/farms.geojson` (WGS84). I picked them on 2026-12-07
from Esri World Imagery, which I looked at but didn't save to this repo. I started with
overviews of the Liwa Crescent around Mezaira'a (53.60–54.08 °E), then zoomed in on likely
clusters at about 2 m per pixel.

I only kept a block if it passed all of these:

- The canopy shows the regular grid of single palm crowns (dark dots in rows), not the flat
  texture of fodder or the bright roofs of greenhouses.
- It's big enough to hold several 100 m WaPOR pixels, so at least about 0.5 km on each side.
- The rectangle stays inside the farmed area. Some sand between blocks still gets in. The
  Earth Engine script would mask it out with ESA WorldCover's tree class, but the WaPOR run
  that produced the current results (`wapor_cog.py`) averages the whole rectangle.

I didn't record owners, names or addresses.

| ID | Centre (lat, lon) | Size (approx.) | Confidence | Why |
|---|---|---|---|---|
| W2 | 23.1063, 53.6390 | 0.8 × 0.5 km | high | A single plantation with an even palm grid and sand all round. The cleanest of the seven. |
| W1 | 23.1155, 53.6650 | 0.8 × 1.0 km | high | The dense south-east part of a large walled estate. Leaves out the sparse northern section and the landscaped garden. |
| A | 23.1880, 53.7990 | 0.8 × 1.3 km | medium | Tree farms north of Mezaira'a, along the Madinat Zayed road. Mostly palm grids, plus a few greenhouses and open plots. |
| C | 23.1620, 53.8855 | 1.3 × 0.9 km | medium | Dense palm blocks east of Mezaira'a, with strips of sand between them. |
| D | 23.1415, 53.8400 | 1.6 × 0.8 km | medium | A diagonal band of palm blocks. The rectangle takes in some sand. |
| W3 | 23.1520, 53.6860 | 2.0 × 1.1 km | medium | Palm blocks west of Mezaira'a, with some houses mixed in. |
| E1 | 23.1175, 54.0313 | 1.3 × 0.8 km | low | Farms where the Bărbulescu (2020) wells cluster. Palms mixed with bare plots. I kept it to link the satellite and salinity work, but its ET should come out lower. |

I rejected one cluster at about 23.17 °N, 53.75 °E. It has too many greenhouses and fodder
fields among the palms to call it palm-dominated.

I chose these by eye from imagery of a single date. Farms change, and some blocks may have
young palms or fodder growing underneath. Check the polygons against current imagery before
relying on them.
