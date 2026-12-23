# iOS Shell (Planned)

Native iOS host app (Swift + SwiftUI + SceneKit/RealityKit) linking `core-c/` as a static library via a C bridging header.

See [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md) for the planned directory structure, static library integration, threading model, and memory ownership rules (`gc_mesh_free`).
See [docs/GLB_CONTRACT.md](../docs/GLB_CONTRACT.md) for the shared mesh and coordinate specification.
