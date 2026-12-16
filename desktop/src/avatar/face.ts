import * as THREE from 'three';
import { VISEMES, type Viseme } from './visemes';

/**
 * A face to move: the shapes it can take by name (ARKit's `jawOpen`, `eyeBlinkLeft`, ... or the
 * Oculus `viseme_aa`, ...), and the bones that turn its head and eyes. Made from a model a person
 * loads (`faceOf`) or drawn here (holo.ts): the stage moves both the same way.
 */
export interface Face {
  /** Every shape asked for this frame, 0..1; a shape the face lacks is passed over. */
  set(shapes: Record<string, number>): void;
  /** Whether it carries the visemes itself, so the mouth is moved through them and not through ARKit's shapes. */
  readonly visemes: boolean;
  /** Whether it can move its mouth at all: some shape of the mouth, or a jaw bone. */
  readonly mouth: boolean;
  /** How many of its shapes are known here: said to the person when a model is loaded. */
  readonly shapeCount: number;
  /** The bone, or group, turned for the head's sway and nods. */
  readonly head: THREE.Object3D | null;
  /** The point the camera looks at, in world space. */
  focus(): THREE.Vector3;
  /** How tall the framed part is, in world units, for the camera's distance. */
  readonly size: number;
}

/** A shape's name made comparable across makers: `Eye_Blink_L`, `eyeBlinkLeft`, `blendShape1.eyeBlinkLeft` are one. */
export function shapeKey(name: string): string {
  const last = name.split(/[.:|]/).at(-1) ?? name;
  return last
    .replace(/^(A\d\d_|ARKit_|arkit_)/, '')
    .replace(/[_\s-]?L$/, 'Left')
    .replace(/[_\s-]?R$/, 'Right')
    .toLowerCase()
    .replace(/[^a-z0-9]/g, '');
}

const VISEME_KEYS = new Map<string, Viseme>(VISEMES.map((one) => [shapeKey(`viseme_${one}`), one]));

interface Slot {
  mesh: THREE.Mesh;
  index: number;
}

/** The face in a loaded model: every mesh's shapes gathered by name, a head, jaw and eye bones found by theirs. */
export function faceOf(root: THREE.Object3D): Face {
  const slots = new Map<string, Slot[]>();
  let head: THREE.Object3D | null = null;
  let neck: THREE.Object3D | null = null;
  let jaw: THREE.Object3D | null = null;
  root.traverse((node) => {
    const mesh = node as THREE.Mesh;
    if (mesh.isMesh && mesh.morphTargetDictionary && mesh.morphTargetInfluences) {
      for (const [name, index] of Object.entries(mesh.morphTargetDictionary)) {
        const key = shapeKey(name);
        slots.set(key, [...(slots.get(key) ?? []), { mesh, index }]);
      }
    }
    const bone = node.name.toLowerCase();
    if (!head && /(^|[^a-z])head$/.test(bone)) head = node;
    if (!neck && /neck/.test(bone)) neck = node;
    if (!jaw && /jaw/.test(bone) && !(node as THREE.Mesh).isMesh) jaw = node;
  });

  const visemes = [...VISEME_KEYS.keys()].filter((key) => key !== 'visemesil' && slots.has(key)).length >= 5;
  const mouthShapes = ['jawopen', 'mouthopen', 'mouthfunnel', 'mouthclose'].some((key) => slots.has(key));
  const jawBone = jaw as THREE.Object3D | null;
  const jawRest = jawBone ? jawBone.rotation.x : 0;

  // The framing: the head bone where there is one, the model's box otherwise.
  const box = new THREE.Box3().setFromObject(root);
  const height = box.max.y - box.min.y;
  const headBone = (head ?? neck) as THREE.Object3D | null;
  const bodyHeight = height > 0 ? height : 1;
  // A body (Avaturn, MetaPerson and Character Creator export people about 1.7 m tall) is framed at
  // its head; a bust or a head alone, a fraction of that, whole.
  const fullBody = headBone !== null && height > 0.8;

  return {
    visemes,
    mouth: visemes || mouthShapes || jawBone !== null,
    shapeCount: [...slots.keys()].length,
    head: headBone,
    size: fullBody ? Math.max(0.3, bodyHeight * 0.16) : Math.max(height, 0.01),
    focus() {
      if (headBone && fullBody) {
        const at = headBone.getWorldPosition(new THREE.Vector3());
        return at.add(new THREE.Vector3(0, bodyHeight * 0.04, 0));
      }
      const middle = box.getCenter(new THREE.Vector3());
      // A bust or a head alone: a little above its middle, where the eyes are.
      return middle.add(new THREE.Vector3(0, height * 0.08, 0));
    },
    set(shapes) {
      for (const list of slots.values()) for (const slot of list) slot.mesh.morphTargetInfluences![slot.index] = 0;
      for (const [name, value] of Object.entries(shapes)) {
        const list = slots.get(shapeKey(name));
        if (list) for (const slot of list) slot.mesh.morphTargetInfluences![slot.index] = Math.min(1, Math.max(0, value));
      }
      // A model with a jaw bone and no shape that opens it: the bone turned instead.
      if (jawBone && !slots.has('jawopen') && !visemes) jawBone.rotation.x = jawRest + (shapes.jawOpen ?? 0) * 0.35;
    },
  };
}

/** The viseme shape names a face that carries visemes is moved with, as Oculus names them. */
export function visemeShapes(visemes: Partial<Record<Viseme, number>>): Record<string, number> {
  const out: Record<string, number> = {};
  for (const [viseme, weight] of Object.entries(visemes)) if (viseme !== 'sil' && weight) out[`viseme_${viseme}`] = weight;
  return out;
}
