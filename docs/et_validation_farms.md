# Date-palm farm polygons for the satellite ET check

The polygons are in `eval/et_validation/farms.geojson` (WGS84). They were chosen on
2026-12-07 by looking at Esri World Imagery exports, viewed only and not saved in this repo.
I first looked at overviews of the Liwa Crescent around Mezaira'a (53.60–54.08 °E), then
zoomed in on candidate clusters at about 2 m per pixel.

**Selection rules**
- The canopy shows the regular grid of individual palm crowns (dark dots in rows), not the
  flat texture of fodder fields or the bright roofs of greenhouses.
- The block is large enough to hold several 100 m WaPOR L2 pixels (at least about 0.5 km
  on each side).
- The rectangle stays inside the farmed area. Sand strips between blocks are removed later
  by the ESA WorldCover tree-cover mask.
- No owner, name or address information is recorded.

| ID | Centre (lat, lon) | Size (approx.) | Confidence | Why |
|---|---|---|---|---|
| W2 | 23.1063, 53.6390 | 0.8 × 0.5 km | high | One plantation with a uniform, regular palm grid and sand all around. The cleanest example. |
| W1 | 23.1155, 53.6650 | 0.8 × 1.0 km | high | South-east core of a large walled estate: dense palm blocks. Excludes the sparse northern section and the landscaped garden. |
| A | 23.1880, 53.7990 | 0.8 × 1.3 km | medium | Block of tree farms north of Mezaira'a along the Madinat Zayed road. Mostly palm grids, with a few greenhouses and open plots. |
| C | 23.1620, 53.8855 | 1.3 × 0.9 km | medium | Cluster of dense palm blocks east of Mezaira'a, with sand strips between the blocks. |
| D | 23.1415, 53.8400 | 1.6 × 0.8 km | medium | Diagonal band of palm blocks. The rectangle includes some sand. |
| W3 | 23.1520, 53.6860 | 2.0 × 1.1 km | medium | Palm-block cluster west of Mezaira'a, with some houses. |
| E1 | 23.1175, 54.0313 | 1.3 × 0.8 km | low | Farm blocks where the Barbulescu (2020) wells cluster. A mix of palms and bare plots. Kept to link the ET and salinity work, but expect lower ET. |

**Rejected:** a cluster at about 23.17 °N, 53.75 °E. It mixes greenhouses, fodder fields and
palms too much to call palm-dominated.

**Limitations:** the choice was made by eye on one date of imagery. Farms change, and some
blocks may hold young palms or an understorey of fodder. Check the polygons against current
imagery before using the results.
