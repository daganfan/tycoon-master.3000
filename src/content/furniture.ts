/** Build-mode furniture: footprints are in grid cells (see sim/build.ts). */
export interface FurnitureDef {
  id: string;
  name: string;
  icon: string;
  /** Footprint in cells (before rotation). */
  w: number;
  d: number;
  /** Height in metres (for the 3D box). */
  h: number;
  color: string;
  /** Base price in Cash (inflates with progression). */
  cost: number;
}

export const FURNITURE: FurnitureDef[] = [
  { id: 'sofa', name: 'Sofa', icon: '🛋️', w: 4, d: 2, h: 0.8, color: '#7a4e9b', cost: 400_000 },
  { id: 'table', name: 'Coffee Table', icon: '🪵', w: 2, d: 2, h: 0.45, color: '#8a5a2b', cost: 150_000 },
  { id: 'bookshelf', name: 'Bookshelf', icon: '📚', w: 3, d: 1, h: 1.8, color: '#6b4226', cost: 300_000 },
  { id: 'rug', name: 'Rug', icon: '🟥', w: 4, d: 3, h: 0.03, color: '#b23a48', cost: 120_000 },
  { id: 'plant', name: 'Big Plant', icon: '🪴', w: 1, d: 1, h: 1.3, color: '#2f8f4e', cost: 80_000 },
  { id: 'bed', name: 'Bed', icon: '🛏️', w: 4, d: 3, h: 0.6, color: '#3b6ea8', cost: 500_000 },
  { id: 'arcade', name: 'Arcade Cabinet', icon: '🕹️', w: 2, d: 2, h: 1.7, color: '#222a66', cost: 900_000 },
  { id: 'lamp', name: 'Floor Lamp', icon: '💡', w: 1, d: 1, h: 1.6, color: '#f2d36b', cost: 100_000 },
];

export const furnitureById = (id: string): FurnitureDef | undefined => FURNITURE.find((f) => f.id === id);
