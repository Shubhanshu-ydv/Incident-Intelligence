import * as T from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

export function mount(el: HTMLCanvasElement, onReady: () => void) {
  const renderer = new T.WebGLRenderer({
    canvas: el,
    antialias: true,
    alpha: true,
    powerPreference: "low-power",
  });
  renderer.toneMapping = T.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.03;
  const scene = new T.Scene(),
    camera = new T.OrthographicCamera(-2, 2, 2, -2, 0.1, 40);
  camera.position.set(0, 0, 10);
  const env = new T.PMREMGenerator(renderer),
    room = new RoomEnvironment();
  const studio = env.fromScene(room, 0.04);
  scene.environment = studio.texture;
  scene.environmentIntensity = 0.95;
  room.dispose();
  env.dispose();
  const group = (parent, x = 0, y = 0, z = 0) => {
    const obj = new T.Group();
    obj.position.set(x, y, z);
    parent.add(obj);
    return obj;
  };
  const unit = group(scene),
    head = group(unit, 0, 0.53, 0),
    torso = group(unit, 0, -0.97, 0);
  const mat = (color, metalness = 0.12, roughness = 0.29, other = {}) =>
    new T.MeshStandardMaterial({ color, roughness, metalness, ...other });
  const ceramic = mat(0xf8f7f5, 0.14, 0.25),
    silver = mat(0xb5b6bd, 0.73, 0.28),
    pearl = mat(0xdddfe6, 0.22, 0.36),
    graphite = mat(0x24252a, 0.62, 0.32),
    rubber = mat(0x101117, 0.15, 0.43),
    orange = mat(0xff5500, 0.26, 0.24, {
      emissive: 0xff4900,
      emissiveIntensity: 0.42,
    }),
    gold = mat(0xff9500, 0.36, 0.22, {
      emissive: 0xff6a00,
      emissiveIntensity: 0.86,
    }),
    light = new T.MeshBasicMaterial({ color: 0xff7926, toneMapped: false });
  const mesh = (parent, geometry, material, x, y, z) => {
    let obj = new T.Mesh(geometry, material);
    obj.position.set(x, y, z);
    parent.add(obj);
    return obj;
  };
  const box = (p, m, w, h, d, r, x = 0, y = 0, z = 0) =>
    mesh(p, new RoundedBoxGeometry(w, h, d, 4, r), m, x, y, z);
  const cyl = (p, m, r, d, x, y, z, axis = "x") => {
    const o = mesh(p, new T.CylinderGeometry(r, r, d, 56), m, x, y, z);
    if (axis == "x") o.rotation.z = Math.PI / 2;
    if (axis == "z") o.rotation.x = Math.PI / 2;
    return o;
  };
  const screen = (p, m, w, h, r, z, bevel = 0.025) => {
    const shape = new T.Shape(),
      x = -w / 2,
      y = -h / 2;
    shape.moveTo(x + r, y);
    shape.lineTo(-x - r, y);
    shape.quadraticCurveTo(-x, y, -x, y + r);
    shape.lineTo(-x, -y - r);
    shape.quadraticCurveTo(-x, -y, -x - r, -y);
    shape.lineTo(x + r, -y);
    shape.quadraticCurveTo(x, -y, x, -y - r);
    shape.lineTo(x, y + r);
    shape.quadraticCurveTo(x, y, x + r, y);
    return mesh(
      p,
      new T.ExtrudeGeometry(shape, {
        depth: 0.032,
        bevelEnabled: true,
        bevelSegments: 5,
        steps: 1,
        bevelSize: bevel,
        bevelThickness: bevel,
        curveSegments: 16,
      }),
      m,
      0,
      0,
      z,
    );
  };
  // Injection-moulded shell, separate visor layers and machined ear caps.
  box(head, pearl, 2.51, 1.92, 1.44, 0.46, 0, 0, -0.18);
  box(head, graphite, 2.54, 1.9, 1.15, 0.38, 0, 0, 0.044);
  box(head, ceramic, 2.57, 1.97, 1.1, 0.41, 0, 0, 0.24);
  screen(head, silver, 2.234, 1.646, 0.425, 0.746, 0.067);
  screen(head, orange, 2.16, 1.59, 0.395, 0.821, 0.087);
  screen(head, gold, 2.057, 1.493, 0.35, 0.922, 0.045);
  screen(head, graphite, 2.006, 1.44, 0.34, 0.972, 0.042);
  screen(head, rubber, 1.909, 1.35, 0.296, 1.012, 0.032);
  const face = document.createElement("canvas");
  face.width = 768;
  face.height = 540;
  const c = face.getContext("2d");
  const tex = new T.CanvasTexture(face);
  tex.colorSpace = T.SRGBColorSpace;
  tex.anisotropy = 4;
  const panel = screen(
    head,
    new T.MeshBasicMaterial({ map: tex, toneMapped: false }),
    1.87,
    1.31,
    0.28,
    1.052,
    0.006,
  );
  const pos = panel.geometry.attributes.position,
    uv = panel.geometry.attributes.uv;
  for (let i = 0; i < pos.count; i++)
    uv.setXY(i, pos.getX(i) / 1.89 + 0.5, pos.getY(i) / 1.33 + 0.5);
  const bg = c.createLinearGradient(0, 0, 295, 540);
  bg.addColorStop(0, "#424044");
  bg.addColorStop(0.55, "#17161b");
  bg.addColorStop(1, "#0b0b0f");
  const grid = document.createElement("canvas");
  grid.width = 768;
  grid.height = 540;
  const g = grid.getContext("2d");
  g.fillStyle = bg;
  g.fillRect(0, 0, 768, 540);
  g.fillStyle = "#ddd9e023";
  for (let x = 0; x < 768; x += 11)
    for (let y = 0; y < 540; y += 11) g.fillRect(x, y, 2.8, 2.8);
  g.fillStyle = "#ffffff0b";
  g.beginPath();
  g.moveTo(0, 0);
  g.lineTo(640, 0);
  g.lineTo(160, 540);
  g.lineTo(0, 540);
  g.fill();
  let lastEye = "";
  function eyes(blink, look, expression, tick) {
    const key = [blink, look, expression, tick].join(":");
    if (key === lastEye) return;
    lastEye = key;
    c.drawImage(grid, 0, 0);
    if (expression === "thinking") {
      for (let i = 0; i < 3; i++) {
        c.beginPath();
        c.fillStyle = i === tick ? "#ff862f" : "#fff4dc";
        c.shadowColor = "#ff872a";
        c.shadowBlur = 35;
        c.arc(242 + 142 * i, 270, i === tick ? 48 : 30, 0, 2 * Math.PI);
        c.fill();
      }
      c.shadowBlur = 0;
    } else
      for (const x of [239, 529]) {
        if (expression === "happy") {
          c.beginPath();
          c.lineWidth = 48;
          c.lineCap = "round";
          c.strokeStyle = "#fff9ee";
          c.shadowColor = "#ffba68";
          c.shadowBlur = 30;
          c.arc(x, 300, 72, Math.PI * 1.08, Math.PI * 1.92);
          c.stroke();
          c.shadowBlur = 0;
          continue;
        }
        c.fillStyle = "#fff9ee";
        c.shadowColor = "#ffc67d";
        c.shadowBlur = 32;
        const h = 144 * blink + 12;
        c.beginPath();
        c.roundRect(x - 39 + look, 270 - h / 2, 78, h, 39);
        c.fill();
        c.shadowBlur = 10;
        c.fill();
        c.shadowBlur = 0;
      }
    tex.needsUpdate = true;
  }
  for (const s of [-1, 1]) {
    cyl(head, graphite, 0.489, 0.24, s * 1.276, -0.01, -0.05);
    cyl(head, silver, 0.44, 0.23, s * 1.358, -0.01, -0.05);
    cyl(head, ceramic, 0.398, 0.21, s * 1.41, -0.01, -0.05);
    cyl(head, orange, 0.277, 0.04, s * 1.52, -0.01, -0.05);
    cyl(head, rubber, 0.218, 0.043, s * 1.545, -0.01, -0.05);
    cyl(head, ceramic, 0.145, 0.034, s * 1.568, -0.01, -0.05);
    for (let i = 0; i < 4; i++)
      box(
        head,
        graphite,
        0.019,
        0.073,
        0.024,
        0.009,
        s * 1.253,
        -0.49 + i * 0.124,
        -0.32,
      );
    for (let i = 0; i < 3; i++)
      box(
        head,
        graphite,
        0.045,
        0.018,
        0.33,
        0.009,
        s * (0.46 + i * 0.105),
        0.983,
        0.18,
      );
  }
  // Offset aerial and rear vents.
  cyl(head, graphite, 0.107, 0.23, 0.83, 0.926, -0.16, "y");
  cyl(head, silver, 0.042, 0.34, 0.83, 1.156, -0.16, "y");
  mesh(head, new T.SphereGeometry(0.118, 32, 20), orange, 0.83, 1.37, -0.16);
  for (let i = -3; i <= 3; i++)
    box(head, graphite, 0.062, 0.48, 0.04, 0.02, i * 0.14, 0, -0.894);
  cyl(torso, graphite, 0.45, 0.32, 0, 0.498, 0, "y");
  cyl(torso, orange, 0.474, 0.076, 0, 0.453, 0, "y");
  box(torso, pearl, 1.395, 0.85, 1.116, 0.31, 0, -0.039, 0);
  box(torso, ceramic, 1.42, 0.75, 1.176, 0.31, 0, 0.06, 0.008);
  cyl(torso, rubber, 0.455, 0.085, 0, -0.46, 0, "y");
  cyl(torso, gold, 0.315, 0.075, 0, -0.506, 0, "y");
  box(torso, graphite, 0.57, 0.205, 0.079, 0.039, 0, 0.04, 0.58);
  for (let i = -1; i <= 1; i++)
    box(
      torso,
      i === 1 ? ceramic : light,
      0.091,
      0.077,
      0.013,
      0.006,
      0.136 * i,
      0.04,
      0.627,
    );
  const arms = [];
  for (const s of [-1, 1]) {
    const arm = group(torso, s * 0.885, 0.118, 0);
    arms.push(arm);
    cyl(arm, graphite, 0.202, 0.29, -s * 0.2, 0, 0);
    box(arm, ceramic, 0.413, 0.625, 0.593, 0.18, s * 0.048, -0.115, 0);
    box(arm, orange, 0.36, 0.142, 0.512, 0.069, s * 0.048, -0.414, 0);
    box(arm, graphite, 0.29, 0.205, 0.44, 0.101, s * 0.048, -0.529, 0);
  }
  const lamp = (x, y, z, color, intensity) => {
    const l = new T.DirectionalLight(color, intensity);
    l.position.set(x, y, z);
    scene.add(l);
  };
  lamp(-3, 6, 4, 0xfff7ef, 2.06);
  lamp(4, 3, -4, 0xfff4df, 3.4);
  lamp(3, -1, -1, 0xcedeff, 0.68);
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const companion = Boolean(el.dataset.mood);
  if (companion) {
    camera.zoom = 0.91;
    camera.updateProjectionMatrix();
  }
  const homeAngle = companion ? 0.22 : -0.47;
  let waveAt = -Infinity,
    answerAt = -Infinity,
    startY = 0,
    moved = false;
  let target = homeAngle,
    turn = target,
    dragging = false,
    origin = 0,
    base = 0,
    look = 0,
    tilt = 0,
    raf = 0,
    visible = true,
    then = 0,
    disposed = false,
    reported = false,
    tiltTarget = 0;
  const size = () => {
    const side = el.clientWidth;
    if (!side) return;
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75, 900 / side));
    renderer.setSize(side, side, false);
  };
  const ro = new ResizeObserver(() => {
    size();
    schedule();
  });
  ro.observe(el);
  size();
  const io = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    schedule();
  });
  io.observe(el);
  function schedule() {
    if (!raf && visible && !disposed) raf = requestAnimationFrame(frame);
  }
  function frame(ms) {
    raf = 0;
    if (!visible || disposed) return;
    if (ms - then < 32 && !dragging) {
      schedule();
      return;
    }
    then = ms;
    const t = reduced.matches ? 0 : ms / 1000;
    turn += (target - turn) * (reduced.matches ? 1 : 0.19);
    tilt += (tiltTarget - tilt) * 0.14;
    const mood = el.dataset.mood;
    const thinking = mood === "thinking";
    const writing = mood === "typing";
    const waveTime = (ms - waveAt) / 1000;
    const answerTime = (ms - answerAt) / 1000;
    const wave =
      !reduced.matches && waveTime < 1.55
        ? Math.sin((Math.PI * waveTime) / 1.55)
        : 0;
    const nod =
      !reduced.matches && answerTime < 1.4
        ? Math.sin(answerTime * 10) * Math.sin((Math.PI * answerTime) / 1.4)
        : 0;
    unit.rotation.set(
      0.118 + tilt,
      turn + Math.sin(t * 0.79) * 0.075,
      -0.048 - wave * 0.08,
    );
    unit.position.y = (companion ? -0.085 : 0.038) + Math.sin(t * 1.65) * 0.072;
    head.rotation.z = 0.045 * Math.sin(t * 0.77) - 0.041;
    head.rotation.y = look * 0.16 + (thinking ? Math.sin(t * 2.4) * 0.17 : 0);
    const pitch = writing ? 0.21 : thinking ? -0.13 : 0;
    head.rotation.x += (pitch - head.rotation.x) * (reduced.matches ? 1 : 0.18);
    head.rotation.z += wave * 0.13 + (thinking ? 0.13 : 0);
    unit.rotation.x += nod * 0.16;
    arms[0].rotation.z = -0.25 - Math.sin(t * 1.7) * 0.06;
    arms[1].rotation.z = 0.29 + Math.sin(t * 1.7 + 0.6) * 0.065;
    if (wave > 0)
      arms[1].rotation.z += wave * (1.94 + Math.sin(waveTime * 16) * 0.34);
    arms[0].rotation.x +=
      ((thinking ? -0.8 : 0) - arms[0].rotation.x) *
      (reduced.matches ? 1 : 0.21);
    const v = Math.abs((t % 4.37) - 3.85);
    const happy = waveTime < 1.55 || answerTime < 2.2;
    eyes(
      thinking ? 1 : Math.round(Math.min(1, v * 8) * 10) / 10,
      thinking ? 0 : Math.round(look * 24),
      thinking ? "thinking" : happy ? "happy" : "",
      thinking ? Math.floor(t * 4) % 3 : 0,
    );
    renderer.render(scene, camera);
    if (!reported) {
      onReady();
      reported = true;
    }
    if (!reduced.matches || dragging || Math.abs(turn - target) > 0.001)
      schedule();
  }
  function down(e) {
    if (e.button !== 0) return;
    dragging = true;
    moved = false;
    startY = e.clientY;
    origin = e.clientX;
    base = target;
    el.setPointerCapture(e.pointerId);
    schedule();
  }
  function move(e) {
    if (dragging) {
      if (Math.hypot(e.clientX - origin, e.clientY - startY) > 5) moved = true;
      target = base + ((e.clientX - origin) * 6) / el.clientWidth;
    } else if (!reduced.matches) {
      look = (e.offsetX / el.clientWidth - 0.5) * 2;
      tiltTarget = (e.offsetY / el.clientHeight - 0.5) * 0.27;
    }
    schedule();
  }
  function stop() {
    dragging = false;
    look = 0;
    tiltTarget = 0;
    schedule();
  }
  function rotate(e) {
    target += e.detail;
    schedule();
  }
  function reset() {
    target = homeAngle;
    stop();
  }
  let timeout = 0;
  function react(e: Event) {
    if (e.type === "pointerup" && (!dragging || moved)) return;
    if (e.type === "expression") {
      answerAt = el.dataset.mood === "answered" ? performance.now() : -Infinity;
    } else {
      waveAt = performance.now();
      reset();
    }
    schedule();
    clearTimeout(timeout);
    timeout = window.setTimeout(schedule, 2250);
  }
  const interactions = companion ? ["pointerup", "wave", "expression"] : [];
  interactions.forEach((name) => el.addEventListener(name, react));
  function restored() {
    size();
    schedule();
  }
  el.addEventListener("webglcontextrestored", restored);
  el.addEventListener("pointerdown", down);
  el.addEventListener("pointermove", move);
  el.addEventListener("lostpointercapture", stop);
  el.addEventListener("pointerleave", stop);
  el.addEventListener("rotate-unit", rotate);
  el.addEventListener("reset-unit", reset);
  reduced.addEventListener("change", schedule);
  schedule();
  return () => {
    disposed = true;
    clearTimeout(timeout);
    interactions.forEach((name) => el.removeEventListener(name, react));
    cancelAnimationFrame(raf);
    ro.disconnect();
    io.disconnect();
    reduced.removeEventListener("change", schedule);
    el.removeEventListener("webglcontextrestored", restored);
    el.removeEventListener("pointerdown", down);
    el.removeEventListener("pointermove", move);
    el.removeEventListener("lostpointercapture", stop);
    el.removeEventListener("pointerleave", stop);
    el.removeEventListener("rotate-unit", rotate);
    el.removeEventListener("reset-unit", reset);
    scene.traverse((o) => {
      if (o.isMesh) {
        o.geometry.dispose();
        o.material.dispose();
      }
    });
    tex.dispose();
    studio.dispose();
    renderer.dispose();
  };
}
