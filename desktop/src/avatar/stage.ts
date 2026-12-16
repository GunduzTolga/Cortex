import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { faceOf, visemeShapes, type Face } from './face';
import { inlineGlbImages } from './glb';
import { makeHolo, type Holo } from './holo';
import type { Speaker } from './speech';
import { arkitOf, visemesAt } from './visemes';

/**
 * The karakter's stage: one WebGL canvas, the face on it (the glowing head drawn in holo.ts, or
 * a .glb the person loads), and the frame loop that keeps it alive. Idle, it breathes, sways a
 * little, blinks every few seconds and looks about; speaking, its mouth follows the Speaker's
 * clock (speech.ts) through the visemes (visemes.ts), and it nods a little with the voice.
 *
 * The loop runs only while the view is in front (setVisible), so a hidden karakter costs nothing.
 */

export interface Loaded {
  /** How many named face shapes the model carries. */
  shapes: number;
  /** Whether its mouth can move at all. */
  mouth: boolean;
  /** Whether it carries the Oculus visemes itself (else ARKit's shapes are used). */
  visemes: boolean;
}

const BLINK_MS = 150;

export class Stage {
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(28, 1, 0.01, 100);
  private controls: OrbitControls;
  private clock = new THREE.Clock();
  private resize: ResizeObserver;
  private lights = new THREE.Group();
  private holo: Holo | null = null;
  private model: THREE.Object3D | null = null;
  private face: Face | null = null;
  private headRest = new THREE.Quaternion();
  private level = 0;
  private nextBlink = 1.5;
  private blinkAt = -1;
  private gaze = { x: 0, y: 0, tx: 0, ty: 0, next: 1 };

  constructor(
    private host: HTMLElement,
    private speaker: Speaker,
  ) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.domElement.style.display = 'block';
    host.appendChild(this.renderer.domElement);

    const environment = new THREE.PMREMGenerator(this.renderer);
    this.scene.environment = environment.fromScene(new RoomEnvironment(), 0.04).texture;
    environment.dispose();
    this.scene.environmentIntensity = 0.6;

    const key = new THREE.DirectionalLight(0xfff1e0, 2.2);
    key.position.set(-1.2, 2, 2.5);
    const fill = new THREE.HemisphereLight(0xdde8ff, 0x20262e, 0.7);
    const rim = new THREE.DirectionalLight(0x5fd8ff, 2.5);
    rim.position.set(1.5, 1.2, -2);
    this.lights.add(key, fill, rim);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.enablePan = false;
    this.controls.minPolarAngle = Math.PI * 0.25;
    this.controls.maxPolarAngle = Math.PI * 0.7;

    this.resize = new ResizeObserver(() => this.fit());
    this.resize.observe(host);
    this.showHolo();
  }

  /** The glowing head, in place of any model loaded. */
  showHolo() {
    this.clearModel();
    this.holo = makeHolo();
    this.scene.add(this.holo.group);
    this.useFace(this.holo.face);
  }

  /** A .glb from the person's disk, in place of what was shown. Throws a GlbError (glb.ts) or the loader's own. */
  async loadGlb(file: ArrayBuffer): Promise<Loaded> {
    const ready = inlineGlbImages(file);
    const loader = new GLTFLoader();
    // Pictures through an <img> from their data: address: the window's policy has no blob: (glb.ts).
    loader.register((parser) => {
      parser.textureLoader = new THREE.TextureLoader(parser.options.manager);
      return { name: 'cortex_inline_images' };
    });
    const gltf = await loader.parseAsync(ready, '');
    this.clearModel();
    this.model = gltf.scene;
    this.scene.add(this.lights, this.model);
    const face = faceOf(this.model);
    this.useFace(face);
    return { shapes: face.shapeCount, mouth: face.mouth, visemes: face.visemes };
  }

  setVisible(visible: boolean) {
    if (visible) {
      this.clock.getDelta();
      this.renderer.setAnimationLoop(() => this.frame());
    } else this.renderer.setAnimationLoop(null);
  }

  dispose() {
    this.renderer.setAnimationLoop(null);
    this.resize.disconnect();
    this.controls.dispose();
    this.clearModel();
    this.scene.environment?.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }

  private useFace(face: Face) {
    this.face = face;
    if (face.head) this.headRest.copy(face.head.quaternion);
    this.fit();
  }

  private clearModel() {
    if (this.holo) {
      this.scene.remove(this.holo.group);
      this.holo.dispose();
      this.holo = null;
    }
    if (this.model) {
      this.scene.remove(this.model, this.lights);
      this.model.traverse((node) => {
        const mesh = node as THREE.Mesh;
        if (!mesh.isMesh) return;
        mesh.geometry.dispose();
        for (const material of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) {
          for (const value of Object.values(material)) if (value instanceof THREE.Texture) value.dispose();
          material.dispose();
        }
      });
      this.model = null;
    }
    this.face = null;
  }

  /** The camera framed on the face, as tall as the view allows. */
  private fit() {
    const width = this.host.clientWidth || 1;
    const height = this.host.clientHeight || 1;
    this.renderer.setSize(width, height, false);
    this.renderer.domElement.style.width = '100%';
    this.renderer.domElement.style.height = '100%';
    this.camera.aspect = width / height;
    if (!this.face) return this.camera.updateProjectionMatrix();
    const focus = this.face.focus();
    const fov = THREE.MathUtils.degToRad(this.camera.fov);
    const tall = Math.max(this.face.size, this.face.size / this.camera.aspect);
    const distance = (tall / 2 / Math.tan(fov / 2)) * 1.15;
    this.camera.near = distance / 100;
    this.camera.far = distance * 100;
    this.camera.position.set(focus.x, focus.y, focus.z + distance);
    this.camera.updateProjectionMatrix();
    this.controls.target.copy(focus);
    this.controls.minDistance = distance * 0.4;
    this.controls.maxDistance = distance * 2.5;
    this.controls.update();
  }

  private frame() {
    const delta = Math.min(this.clock.getDelta(), 0.1);
    const time = this.clock.elapsedTime;
    const face = this.face;
    if (face) face.set(this.shapes(time, delta));
    this.holo?.update(time, this.level);
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }

  /** Every shape the face takes this frame: the mouth's from the voice, the blinks', the gaze's, the head's sway. */
  private shapes(time: number, delta: number): Record<string, number> {
    const face = this.face!;
    const spoken = this.speaker.position();
    const visemes = spoken ? visemesAt(spoken.timeline, spoken.at) : {};
    const out: Record<string, number> = face.visemes ? visemeShapes(visemes) : arkitOf(visemes);
    if (face.visemes) Object.assign(out, { jawOpen: arkitOf(visemes).jawOpen ?? 0 });

    // How open the mouth is, smoothed: the rings' and the nod's measure of the voice.
    const open = Math.max(visemes.aa ?? 0, visemes.O ?? 0, (visemes.E ?? 0) * 0.8, (visemes.U ?? 0) * 0.6, (visemes.I ?? 0) * 0.6);
    this.level += (open - this.level) * Math.min(1, delta * 14);

    // A blink every two to six seconds, now and then two together.
    if (time >= this.nextBlink) {
      this.blinkAt = time;
      this.nextBlink = time + (Math.random() < 0.15 ? 0.3 : 2 + Math.random() * 4);
    }
    const since = (time - this.blinkAt) * 1000;
    const blink = since >= 0 && since < BLINK_MS ? Math.sin((since / BLINK_MS) * Math.PI) : 0;
    out.eyeBlinkLeft = blink;
    out.eyeBlinkRight = blink;

    // A glance somewhere near every second or three, the eyes moving there quickly.
    if (time >= this.gaze.next) {
      this.gaze.tx = (Math.random() - 0.5) * 0.5;
      this.gaze.ty = (Math.random() - 0.5) * 0.3;
      this.gaze.next = time + 1 + Math.random() * 2.5;
    }
    this.gaze.x += (this.gaze.tx - this.gaze.x) * Math.min(1, delta * 18);
    this.gaze.y += (this.gaze.ty - this.gaze.y) * Math.min(1, delta * 18);
    const right = Math.max(0, this.gaze.x);
    const left = Math.max(0, -this.gaze.x);
    Object.assign(out, {
      eyeLookOutRight: right,
      eyeLookInLeft: right,
      eyeLookOutLeft: left,
      eyeLookInRight: left,
      eyeLookUpLeft: Math.max(0, this.gaze.y),
      eyeLookUpRight: Math.max(0, this.gaze.y),
      eyeLookDownLeft: Math.max(0, -this.gaze.y),
      eyeLookDownRight: Math.max(0, -this.gaze.y),
    });
    // A trace of a smile at rest, gone while it speaks.
    if (!spoken) {
      out.mouthSmileLeft = Math.max(out.mouthSmileLeft ?? 0, 0.08);
      out.mouthSmileRight = Math.max(out.mouthSmileRight ?? 0, 0.08);
    }

    // The head: a slow sway, and a small nod with the voice.
    if (face.head) {
      const sway = new THREE.Euler(
        Math.sin(time * 0.7) * 0.02 + Math.sin(time * 6.5) * 0.025 * this.level - this.gaze.y * 0.05,
        Math.sin(time * 0.45) * 0.05 + this.gaze.x * 0.08,
        Math.sin(time * 0.3) * 0.015,
      );
      face.head.quaternion.copy(this.headRest).multiply(new THREE.Quaternion().setFromEuler(sway));
    }
    return out;
  }
}
