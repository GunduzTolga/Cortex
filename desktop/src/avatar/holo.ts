import * as THREE from 'three';
import type { Face } from './face';

/**
 * The karakter's own face, before a person loads theirs: a glowing head of light lines in the
 * manner of a film's assistant, with eyes that blink and a mouth that takes the same shapes a
 * real face's ARKit shapes would (jawOpen, mouthFunnel, mouthPucker, mouthStretch, mouthSmile,
 * mouthPress, eyeBlink). Drawn in code, so it ships with the app under its own licence and needs
 * no file. Around it, rings that turn, and one that swells with the voice.
 */

export interface Holo {
  face: Face;
  /** Everything drawn: the head and its rings. */
  group: THREE.Group;
  /** One frame: `time` in seconds, `level` how loud the speech is now (0..1). */
  update(time: number, level: number): void;
  dispose(): void;
}

const CYAN = new THREE.Color('#5fd8ff');
const DEEP = new THREE.Color('#0a6c96');

/** The head's surface, a sphere pressed into a head's shape: narrower, taller, a chin. */
function shapeHead(geometry: THREE.BufferGeometry) {
  const at = geometry.getAttribute('position') as THREE.BufferAttribute;
  const point = new THREE.Vector3();
  for (let i = 0; i < at.count; i += 1) {
    point.fromBufferAttribute(at, i);
    const below = Math.max(0, -point.y);
    // The jaw narrows toward the chin; the back of the skull reaches further than the face.
    const narrow = 1 - below * below * 0.35;
    point.x *= 0.78 * narrow;
    point.z *= (point.z < 0 ? 0.95 : 0.86) * (1 - below * below * 0.18);
    point.y *= 1.08;
    at.setXYZ(i, point.x, point.y, point.z);
  }
  at.needsUpdate = true;
  geometry.computeVertexNormals();
}

/** A glow that is brightest at the head's edge, as light on glass. */
function rimMaterial() {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: { color: { value: CYAN.clone() }, strength: { value: 0.55 } },
    vertexShader: `
      varying vec3 vNormal;
      varying vec3 vView;
      void main() {
        vec4 world = modelViewMatrix * vec4(position, 1.0);
        vNormal = normalize(normalMatrix * normal);
        vView = normalize(-world.xyz);
        gl_Position = projectionMatrix * world;
      }`,
    fragmentShader: `
      uniform vec3 color;
      uniform float strength;
      varying vec3 vNormal;
      varying vec3 vView;
      void main() {
        float rim = pow(1.0 - max(dot(vNormal, vView), 0.0), 2.2);
        gl_FragColor = vec4(color * rim * strength, rim * strength);
      }`,
  });
}

function ring(radius: number, width: number, opacity: number, dashes = 0) {
  const geometry = new THREE.RingGeometry(radius, radius + width, 160, 1, 0, Math.PI * 2);
  const material = new THREE.MeshBasicMaterial({ color: CYAN, transparent: true, opacity, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false });
  const mesh = new THREE.Mesh(geometry, material);
  if (dashes) {
    // Gaps cut by leaving out every other run of segments.
    const index = geometry.getIndex()!;
    const kept: number[] = [];
    const per = index.count / 160;
    for (let s = 0; s < 160; s += 1) if (Math.floor((s / 160) * dashes * 2) % 2 === 0) for (let k = 0; k < per; k += 1) kept.push(index.getX(s * per + k));
    geometry.setIndex(kept);
  }
  return mesh;
}

export function makeHolo(): Holo {
  const group = new THREE.Group();
  const head = new THREE.Group();
  group.add(head);

  const surface = new THREE.SphereGeometry(1, 40, 32);
  shapeHead(surface);
  const wire = new THREE.LineSegments(
    new THREE.WireframeGeometry(surface),
    new THREE.LineBasicMaterial({ color: DEEP, transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, depthWrite: false }),
  );
  const dots = new THREE.Points(surface, new THREE.PointsMaterial({ color: CYAN, size: 0.018, transparent: true, opacity: 0.8, blending: THREE.AdditiveBlending, depthWrite: false }));
  const glow = new THREE.Mesh(surface, rimMaterial());
  head.add(wire, dots, glow);

  // The eyes: two lit almonds on the face's front, closed by squashing them.
  const eyeShape = new THREE.Shape();
  eyeShape.absellipse(0, 0, 0.13, 0.055, 0, Math.PI * 2, false, 0);
  const eyeGeometry = new THREE.ShapeGeometry(eyeShape, 24);
  const eyeMaterial = new THREE.MeshBasicMaterial({ color: CYAN, transparent: true, opacity: 0.95, blending: THREE.AdditiveBlending, depthWrite: false });
  const eyes = [-1, 1].map((side) => {
    const eye = new THREE.Mesh(eyeGeometry, eyeMaterial);
    eye.position.set(side * 0.3, 0.18, 0.8);
    eye.rotation.y = side * 0.32;
    head.add(eye);
    return eye;
  });

  // The mouth: an upper and a lower lip, each a line drawn again every frame from the shapes asked.
  const LIP_POINTS = 32;
  const lipMaterial = new THREE.LineBasicMaterial({ color: CYAN, transparent: true, opacity: 0.95, blending: THREE.AdditiveBlending, depthWrite: false });
  const lips = [0, 1].map(() => {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(LIP_POINTS * 3), 3));
    const line = new THREE.Line(geometry, lipMaterial);
    head.add(line);
    return line;
  });
  const mouthFill = new THREE.Mesh(
    new THREE.CircleGeometry(1, 32),
    new THREE.MeshBasicMaterial({ color: DEEP, transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, depthWrite: false }),
  );
  head.add(mouthFill);

  // The rings around: three that turn on their own, one that follows the voice.
  const rings = [ring(1.45, 0.012, 0.5, 24), ring(1.62, 0.006, 0.35), ring(1.8, 0.02, 0.25, 6)];
  rings[0].rotation.x = Math.PI / 2.3;
  rings[1].rotation.x = Math.PI / 1.8;
  rings[2].rotation.x = Math.PI / 2;
  const voice = ring(1.3, 0.01, 0.0);
  voice.rotation.x = Math.PI / 2;
  voice.position.y = -0.95;
  group.add(...rings, voice);

  let shapes: Record<string, number> = {};
  const value = (name: string) => shapes[name] ?? 0;

  function drawMouth() {
    const open = value('jawOpen') + value('mouthLowerDownLeft') * 0.3;
    const round = Math.max(value('mouthFunnel'), value('mouthPucker'));
    const stretch = (value('mouthStretchLeft') + value('mouthStretchRight')) / 2;
    const smile = (value('mouthSmileLeft') + value('mouthSmileRight')) / 2;
    const press = (value('mouthPressLeft') + value('mouthPressRight')) / 2 + value('mouthRollLower') * 0.5;
    const width = 0.24 * (1 + stretch * 0.35 + smile * 0.2 - round * 0.45);
    const gap = Math.max(0, 0.012 + open * 0.2 + round * 0.05 - press * 0.03);
    const y = -0.42;
    lips.forEach((lip, which) => {
      const at = lip.geometry.getAttribute('position') as THREE.BufferAttribute;
      for (let i = 0; i < LIP_POINTS; i += 1) {
        const u = (i / (LIP_POINTS - 1)) * 2 - 1;
        const bow = Math.sqrt(Math.max(0, 1 - u * u));
        const corner = smile * 0.04 * u * u;
        const lift = which === 0 ? gap * 0.35 * bow + 0.006 * bow : -gap * bow;
        const x = u * width;
        at.setXYZ(i, x, y + lift + corner, Math.sqrt(Math.max(0, 0.74 - x * x * 0.9)) + 0.02);
      }
      at.needsUpdate = true;
    });
    mouthFill.position.set(0, y - gap * 0.32, 0.86);
    mouthFill.scale.set(width * 0.9, Math.max(0.001, gap * 0.62), 1);
  }

  const face: Face = {
    visemes: false,
    mouth: true,
    shapeCount: 0,
    head,
    size: 4,
    focus: () => new THREE.Vector3(0, 0, 0),
    set(next) {
      shapes = next;
      const blink = [value('eyeBlinkLeft'), value('eyeBlinkRight')];
      eyes[0].scale.y = Math.max(0.06, 1 - blink[0]);
      eyes[1].scale.y = Math.max(0.06, 1 - blink[1]);
      drawMouth();
    },
  };
  face.set({});

  return {
    face,
    group,
    update(time, level) {
      rings[0].rotation.z = time * 0.25;
      rings[1].rotation.z = -time * 0.12;
      rings[2].rotation.z = time * 0.06;
      const voiceMaterial = voice.material as THREE.MeshBasicMaterial;
      voiceMaterial.opacity = 0.15 + level * 0.7;
      voice.scale.setScalar(1 + level * 0.12);
      (glow.material as THREE.ShaderMaterial).uniforms.strength.value = 0.5 + level * 0.4 + Math.sin(time * 1.3) * 0.05;
      (dots.material as THREE.PointsMaterial).opacity = 0.65 + level * 0.3;
    },
    dispose() {
      group.traverse((node) => {
        const mesh = node as THREE.Mesh;
        mesh.geometry?.dispose();
        const material = mesh.material as THREE.Material | THREE.Material[] | undefined;
        if (Array.isArray(material)) material.forEach((one) => one.dispose());
        else material?.dispose();
      });
    },
  };
}
