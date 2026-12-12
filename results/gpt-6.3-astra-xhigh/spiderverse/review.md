# Aftershock

## Turn 1 audit → surgical fixes

Both establishing shots show a detailed tank, opposing hexagons and a moving spiral. The second frame shifts the debris and lightning. The impact lettering is crisp but its star points cross the inner rings. The parallax capture exposes the same sign occlusion as the first shot. All runtime checks passed.

1. Moderate. The left sign is hidden by the trestle and the right one is crossed by a mast. Move the sign planes outward from the buildings, add supports and omit random antennae on the front towers.
2. Moderate. The nameplate cuts across the conical roof. Reduce the masthead size and shift the tank back.
3. Moderate. The narrow ring faces almost disappear under the Sobel kernel. Widen their strips and reduce the kernel spacing.
4. Polish. The burst obscures the lower left of the portal. Move its anchor down and left and shorten the spikes.
5. Polish. Coarse window noise and high-contrast stippling compete with the center. Group rows and lighten the hatch treatment.

## Turn 2 audit → surgical fixes

The two establishing shots and orbit now show the peak and wider, brighter hexagons. The smaller burst keeps the spiral open and the shock ring is visible. Hero difference was 68.74%. Motion contributes to that measurement. No runtime regression.

1. Moderate. Moving the antenna did not remove the stripes across VOLT. The second tile's 1400-pixel rays spill over the first atlas tile. Clip each tile during painting.
2. Moderate. KICK still loses its first letter behind the cross braces in orbit. Reposition it and align the lower supports and roof.
3. Polish. Long arcs strike through the right sign. Shorten them near the horizon and add chromatic echoes of the moving shards.
4. Polish. The second impact measured only +2.4 dB. Reinforce its electric attack and decouple the bass sequence from visual randomness.

## Turn 3 verification

Both ads are readable in the establishing and offset views. The impact burst leaves the core visible. Lightning can briefly pass across the ads. The software renderer measured 20 fps, so the 60 fps setting is a target. All eight checks passed, including two color targets, live FFT and mute. Impact measured +10.7 dB.
