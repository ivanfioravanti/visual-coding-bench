# Komorebi

## Turn 1 audit → clean-slate rebuild of voxel geometry

The voxel shot and right half of the split show transparent diagonal holes through every roof and treetop despite the clean telemetry. The solid side tracks the same silhouette and the split has a bright front. Real mode shows the balconies, koi and gap between the maple and the roof. Orbit shows the rear brackets, straight trunks and streaks in the sky.

1. Severe. The cube builder reused the first triangle's corner as its fourth vertex. Discard the extracted cube mesh and rebuild from explicit signed axes and neighbor masks.
2. Moderate. The 159,704-instance peak counted both passes and included buried faces. Replace whole-grid draws with sorted face groups, binary cutoffs and a cached mesh shadow map.
3. Moderate. The controls cover the spillway and the spire nearly grazes the frame. Lower the camera target and widen the field.
4. Moderate. The cloud projection clamps the denominator above the horizon, stretching the sky. Map azimuth and elevation instead.
5. Polish. Trunks have minimal taper and simple spherical tufts. Regenerate with bent leaders, branching fans and loose leaves. Move the floating stone light back to the main island.
## Turn 2 audit → surgical fixes

The transparent triangles are gone and the split shows continuous roof ridges and plinths. Real mode now shows koi, the front bank and the spillway lip. Orbit reveals articulated limbs, though the pink crown still reads as a pile of polyhedra. All checks passed. The measured hero difference was 79.12%.

1. Moderate. Peaks protrude through the grass of the islets. The rock radii exceeded the depth to the surface. Reduce their height.
2. Moderate. The sky noise is sampled at too large a scale and creates single giant rectangles. Layer smaller cloud bands and a setting sun.
3. Moderate. The real trees still resemble voxels because the flat leaf clusters use only five sides. Add smooth shading, sprays, bamboo leaves, grass blades and dappled highlights.
4. Polish. Bright highlights overpower the pond. Lower the bright fraction and reflect the bridge and sky in the rippled surface. Add tumbling leaf shapes and lengthen the audio mix ramp.

## Turn 3 verification

Voxel mode shows intact cubes, the split tracks the eave corners, and the real view shows a brighter bank and finer leaf silhouettes. The bamboo is in front of the rear elevation in orbit. The lower waterfall continues behind the controls. No harness warnings. Peak instancing was 60,717 and the audio centroid shifted 1,853 Hz. SwiftShader measured 4.6 fps in the sampled window. The cached shadow map represents the static architecture and planting, so moving fish and dissolving cubes do not cast separate moving shadows.
