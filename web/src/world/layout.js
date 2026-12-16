// The town, placed by hand. x runs east, z runs toward the camera (south), heights are in
// world units; a hero is about one unit tall. Every piece is an upright picture facing the camera.
//   solid: 'house' = a box as wide as the picture and one unit deep, behind its base line
//          'box' = the same for a prop, `depth` deep
//          a number = a circle of that radius around the base, 'fence' = a thin box
//   back:  how far behind its base line the middle of that circle is
//   round: its picture shows it from a little above, a round thing whose front edge is the base
//          line: whoever stands in front of the circle's middle is drawn in front of it
//   foot:  a line of shade follows the lower outline of its picture, up to this share of its height
//   glow:  how strongly its lit windows or lamp shine
//   pool:  the warm light it throws on the ground in front of it [radius, strength]
//   window: false = low or thin enough that the hero stays readable behind it: no window is
//          opened in it (a fountain with a hole in its column looked broken)

export const BOUNDS = { x0: -8.3, x1: 8.3, z0: -4.3, z1: 4.5 };
export const LIGHT_RECT = { x0: -18, z0: -14, w: 36, d: 26 }; // what the light map covers

export const PIECES = [
  // far row, half lost in the haze
  { p: 'house_tall_b', x: -5.0, z: -9.0, h: 5.2, glow: 0.8 },
  { p: 'house_tower', x: 0.1, z: -8.2, h: 7.2, glow: 0.9 },
  { p: 'house_inn_b', x: 5.2, z: -9.2, h: 4.6, glow: 0.8 },
  { p: 'tree_b', x: -9.6, z: -8.6, h: 4.2 },
  { p: 'tree', x: 10.2, z: -8.4, h: 4.4 },
  { p: 'house_round_b', x: -12.5, z: -6.5, h: 4.0, glow: 0.8 },
  { p: 'house_bakery_b', x: 12.6, z: -6.2, h: 3.9, glow: 0.8 },
  // north side of the square
  { p: 'house_inn', x: -6.3, z: -5.0, h: 4.5, glow: 1, solid: 'house', pool: [3.0, 0.34] },
  { p: 'house_bakery', x: -2.2, z: -5.2, h: 3.9, glow: 1, solid: 'house', pool: [3.0, 0.42] },
  { p: 'house_shop', x: 2.3, z: -5.1, h: 4.1, glow: 1, solid: 'house', pool: [2.8, 0.32] },
  { p: 'house_round', x: 6.7, z: -5.0, h: 3.8, glow: 1, solid: 'house', pool: [2.8, 0.32] },
  // west and east sides
  { p: 'house_tall', x: -9.6, z: -1.7, h: 4.6, glow: 1, solid: 'house', pool: [2.6, 0.28] },
  { p: 'house_wide', x: -10.4, z: 2.6, h: 2.9, glow: 1, solid: 'house', pool: [2.6, 0.28] },
  { p: 'house_small', x: 10.1, z: -1.5, h: 3.5, glow: 1, solid: 'house', pool: [2.6, 0.28] },
  { p: 'house_round_b', x: 10.5, z: 2.9, h: 3.6, glow: 1, solid: 'house', pool: [2.6, 0.28] },
  // the square
  // from 1 December to 6 January a Christmas tree stands next to the fountain (`festive`): dark
  // until the last paper lantern is lit. Right behind the fountain, the fountain hid half of it.
  { p: 'xmas_tree', x: -2.6, z: -1.3, h: 3.0, solid: 0.38, back: 0.15, id: 'xmas', festive: true },
  { p: 'fountain', x: 0, z: -0.2, h: 1.95, solid: 1.0, back: 1.15, round: true, id: 'fountain', dim: 1.3, window: false, foot: 0.4 },
  { p: 'lamp_post', x: -3.9, z: -2.3, h: 2.7, glow: 1.2, solid: 0.16, lamp: true, window: false },
  { p: 'lamp_post', x: 3.9, z: -2.3, h: 2.7, glow: 1.2, solid: 0.16, lamp: true, window: false },
  { p: 'lamp_post', x: -7.7, z: 3.1, h: 2.7, glow: 1.2, solid: 0.16, lamp: true, window: false },
  { p: 'lamp_post', x: 7.9, z: 1.9, h: 2.7, glow: 1.2, solid: 0.16, lamp: true, window: false },
  // paper lanterns set down on the ground light the middle and the south of the square
  { p: 'lantern', x: -3.75, z: 1.05, h: 0.36, solid: 0.14, lamp: true },
  { p: 'lantern', x: 3.1, z: 3.45, h: 0.33, solid: 0.14, lamp: true },
  { p: 'lantern', x: -1.2, z: 4.3, h: 0.36, solid: 0.14, lamp: true },
  { p: 'lantern', x: 1.3, z: -1.6, h: 0.3, solid: 0.14, lamp: true },
  { p: 'lantern', x: 5.2, z: 0.45, h: 0.33, solid: 0.14, lamp: true },
  { p: 'lantern', x: 0.9, z: 1.2, h: 0.33, solid: 0.14, lamp: true },
  { p: 'lantern', x: -5.2, z: 3.6, h: 0.3, solid: 0.14, lamp: true },
  { p: 'lantern', x: 5.6, z: 3.9, h: 0.33, solid: 0.14, lamp: true },
  { p: 'lantern', x: -1.5, z: -3.6, h: 0.3, solid: 0.14, lamp: true },
  { p: 'stall', x: -5.1, z: -2.9, h: 2.0, solid: 0.95, back: 0.5 },
  { p: 'cart', x: 5.6, z: -3.3, h: 1.35, solid: 0.6, back: 0.35 },
  { p: 'barrels', x: -7.9, z: -3.6, h: 1.3, solid: 0.42, back: 0.2, pool: [2.6, 0.4] },
  { p: 'well', x: 6.3, z: 0.2, h: 1.9, solid: 0.6, back: 0.4 },
  { p: 'bench', x: -2.9, z: 1.0, h: 0.8, solid: 0.5, back: 0.2, window: false },
  { p: 'signpost', x: 2.6, z: 3.3, h: 1.35, solid: 0.14, window: false },
  { p: 'tree', x: -7.2, z: 0.4, h: 3.3, solid: 0.3, id: 'tree' },
  { p: 'tree_b', x: 7.6, z: 4.0, h: 3.1, solid: 0.3, id: 'tree' },
  // south edge and the out-of-focus foreground
  { p: 'fence', x: -6.9, z: 5.0, h: 0.72, solid: 'fence', window: false },
  { p: 'fence', x: -4.2, z: 5.0, h: 0.72, solid: 'fence', window: false },
  { p: 'fence', x: 4.4, z: 5.05, h: 0.72, solid: 'fence', window: false },
  { p: 'barrels', x: 9.6, z: 5.6, h: 1.2 },
  { p: 'tree', x: -10.6, z: 6.4, h: 3.8 },
  { p: 'tree_b', x: 11.5, z: 6.8, h: 3.6 },
];

// Strings of paper lanterns: from, to (x, y, z), how far the line sags, how many lanterns.
export const STRINGS = [
  { a: [-6.3, 4.15, -4.9], b: [2.3, 3.9, -4.9], sag: 0.7, n: 7 },
  { a: [2.3, 3.9, -4.9], b: [10.0, 3.5, -1.6], sag: 0.5, n: 5 },
  { a: [-9.6, 4.3, -1.6], b: [-2.2, 3.8, -5.0], sag: 0.6, n: 5 },
  { a: [-2.2, 3.8, -5.0], b: [0.1, 5.6, -8.1], sag: 0.3, n: 3 },
  { a: [0.1, 5.6, -8.1], b: [6.7, 3.7, -5.0], sag: 0.6, n: 5 },
];

// Where the four heroes stand when the page opens.
export const SPAWNS = {
  librarian: { x: -1.5, z: 2.3 },
  shepherdess: { x: 3.6, z: -0.9 },
  keeper: { x: -4.4, z: -0.6 },
  cook: { x: -1.0, z: -2.9 },
};
export const FIRST = 'librarian'; // the hero you play when the page opens

// One colour per hero for the burst of their action, taken from their clothes.
export const TINT = {
  shepherdess: [0.45, 0.72, 1.0],
  keeper: [1.0, 0.92, 0.7],
  librarian: [0.78, 0.45, 1.0],
  cook: [1.0, 0.42, 0.36],
};
