/** Saturn as a lit sphere, computed per pixel so belts, terminator and ring shadow all agree. */

export const INNER = 1.42; // ring edges, in planet radii
export const OUTER = 2.65;

const length = Math.hypot(-0.5, 0.48, 0.78);
export const LIGHT = { x: -0.5 / length, y: 0.48 / length, z: 0.78 / length }; // right, up, toward the viewer

type Colour = [number, number, number];
/** Belt colours from the south pole to the north pole, by sine of latitude. */
const BELTS: [number, Colour][] = [
  [-1, [122, 152, 190]], [-0.8, [150, 178, 208]], [-0.62, [196, 212, 228]], [-0.5, [172, 194, 217]],
  [-0.34, [214, 225, 235]], [-0.2, [190, 207, 224]], [-0.06, [232, 238, 243]], [0.1, [240, 243, 245]],
  [0.22, [208, 221, 233]], [0.36, [222, 231, 239]], [0.48, [168, 193, 220]], [0.62, [186, 206, 227]],
  [0.76, [128, 164, 206]], [0.9, [100, 141, 191]], [1, [76, 118, 172]],
];

function belt(latitude: number): Colour {
  // Thin, uneven streaks inside the broad belts.
  const s = latitude
    + 0.012 * Math.sin(latitude * 61) + 0.007 * Math.sin(latitude * 137 + 1.3) + 0.004 * Math.sin(latitude * 283 + 0.4);
  let i = 1;
  while (i < BELTS.length - 1 && s > BELTS[i][0]) i++;
  const [low, a] = BELTS[i - 1];
  const [high, b] = BELTS[i];
  const t = Math.max(0, Math.min(1, (s - low) / (high - low)));
  const smooth = t * t * (3 - 2 * t);
  return [a[0] + (b[0] - a[0]) * smooth, a[1] + (b[1] - a[1]) * smooth, a[2] + (b[2] - a[2]) * smooth];
}

const ease = (low: number, high: number, value: number) => {
  const t = Math.max(0, Math.min(1, (value - low) / (high - low)));
  return t * t * (3 - 2 * t);
};

/** A square bitmap of the planet, `size` pixels across, seen from `tilt` radians above the rings. */
export function renderPlanet(size: number, tilt: number): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const context = canvas.getContext("2d")!;
  const image = context.createImageData(size, size);
  const up = Math.cos(tilt); // the planet's axis, in view space
  const out = Math.sin(tilt);
  const lightOnAxis = LIGHT.y * up + LIGHT.z * out;
  const radius = size / 2;

  for (let row = 0; row < size; row++) {
    const y = (radius - row - 0.5) / radius;
    for (let column = 0; column < size; column++) {
      const x = (column + 0.5 - radius) / radius;
      const distance = Math.hypot(x, y);
      if (distance > 1) continue;
      const z = Math.sqrt(1 - distance * distance);
      const height = y * up + z * out; // above or below the ring plane, also the sine of latitude
      const facing = x * LIGHT.x + y * LIGHT.y + z * LIGHT.z;
      let light = 0.1 + 0.98 * ease(-0.25, 0.95, facing);

      // Follow the ray toward the light. Where it crosses the rings, they cast a shadow.
      const travel = -height / lightOnAxis;
      if (travel > 0) {
        const reach = Math.hypot(x + travel * LIGHT.x, y + travel * LIGHT.y, z + travel * LIGHT.z);
        const inside = ease(INNER - 0.03, INNER + 0.05, reach) * (1 - ease(OUTER - 0.08, OUTER, reach));
        light *= 1 - inside * (0.38 + 0.14 * Math.sin(reach * 23));
      }
      light *= 0.78 + 0.22 * ease(0, 0.5, z); // the limb dims

      const colour = belt(height);
      const at = (row * size + column) * 4;
      // Shade toward the night colour instead of black, so the dark side belongs to the page.
      image.data[at] = 20 + (colour[0] - 20) * light;
      image.data[at + 1] = 32 + (colour[1] - 32) * light;
      image.data[at + 2] = 58 + (colour[2] - 58) * light;
      image.data[at + 3] = 255 * Math.min(1, (1 - distance) * radius);
    }
  }
  context.putImageData(image, 0, 0);
  return canvas;
}

/** Whether the planet blocks the light from a point in the ring plane. */
export function inShadow(across: number, depth: number, tilt: number): boolean {
  const y = -depth * Math.sin(tilt);
  const z = depth * Math.cos(tilt);
  const along = across * LIGHT.x + y * LIGHT.y + z * LIGHT.z;
  return along < 0 && across * across + y * y + z * z - along * along < 1;
}
