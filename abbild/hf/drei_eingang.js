// Ein fester lokaler Baustein für alle 3D-Seiten (Weg W): three.js, Schnitt (CSG) und Zusätze als eine Datei gebündelt
// (Muster: HyperFrames-Beispiel `path-traced-3d`, `source/vendor-entry.js`). Versionen: `package.json` + Lock-Datei.
export * as THREE from "three";
export * as CSG from "three-bvh-csg";
export * as BGU from "three/addons/utils/BufferGeometryUtils.js";
export * as SkeletonUtils from "three/addons/utils/SkeletonUtils.js";
export { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
export { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
export { RenderPass } from "three/addons/postprocessing/RenderPass.js";
export { GTAOPass } from "three/addons/postprocessing/GTAOPass.js";
export { OutputPass } from "three/addons/postprocessing/OutputPass.js";
export { BokehPass } from "three/addons/postprocessing/BokehPass.js"; // Film-Look (`rahmen.js` FILM): Tiefenunschärfe
export { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js"; // Film-Look: Leuchtschein um sehr Helles
export { ShaderPass } from "three/addons/postprocessing/ShaderPass.js"; // Film-Look: Farbstimmung und Korn
export { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
export { ConvexGeometry } from "three/addons/geometries/ConvexGeometry.js";
export { Line2 } from "three/addons/lines/Line2.js";
export { LineGeometry } from "three/addons/lines/LineGeometry.js";
export { LineMaterial } from "three/addons/lines/LineMaterial.js";
export { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
