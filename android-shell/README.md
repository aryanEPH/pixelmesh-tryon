# Android Shell (Planned)

Native Android host app (Kotlin + Jetpack Compose + Filament/SceneView or WebView glTF viewer) linking `core-c/` via Android NDK and JNI.

See [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md) for the planned directory structure, `arm64-v8a` CMake build command, threading model, and memory ownership rules (`gc_mesh_free`).
See [docs/GLB_CONTRACT.md](../docs/GLB_CONTRACT.md) for the shared mesh and coordinate specification.
