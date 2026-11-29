/* Maps the glTF exporter's "bf_intern_meshopt_bridge" API onto the stock libmeshoptimizer that
 * ships inside the PyPI `bpy` wheel (the wheel lacks the bridge; official Blender builds have it). */
#include <stddef.h>
void meshopt_encodeIndexVersion(int);
void meshopt_encodeVertexVersion(int);
size_t meshopt_encodeIndexBufferBound(size_t, size_t);
size_t meshopt_encodeIndexBuffer(unsigned char*, size_t, const unsigned int*, size_t);
size_t meshopt_encodeVertexBufferBound(size_t, size_t);
size_t meshopt_encodeVertexBuffer(unsigned char*, size_t, const void*, size_t, size_t);
size_t meshopt_encodeIndexSequenceBound(size_t, size_t);
size_t meshopt_encodeIndexSequence(unsigned char*, size_t, const unsigned int*, size_t);
void meshopt_encodeFilterOct(void*, size_t, size_t, int, const float*);
void meshopt_encodeFilterQuat(void*, size_t, size_t, int, const float*);
void meshopt_encodeFilterExp(void*, size_t, size_t, int, const float*, int);
void encodeIndexVersion(int v) { meshopt_encodeIndexVersion(v); }
void encodeVertexVersion(int v) { meshopt_encodeVertexVersion(v); }
size_t encodeIndexBufferBound(size_t a, size_t b) { return meshopt_encodeIndexBufferBound(a, b); }
size_t encodeIndexBuffer(unsigned char* d, size_t n, const unsigned int* i, size_t c) { return meshopt_encodeIndexBuffer(d, n, i, c); }
size_t encodeVertexBufferBound(size_t a, size_t b) { return meshopt_encodeVertexBufferBound(a, b); }
size_t encodeVertexBuffer(unsigned char* d, size_t n, const void* v, size_t c, size_t s) { return meshopt_encodeVertexBuffer(d, n, v, c, s); }
size_t encodeIndexSequenceBound(size_t a, size_t b) { return meshopt_encodeIndexSequenceBound(a, b); }
size_t encodeIndexSequence(unsigned char* d, size_t n, const unsigned int* i, size_t c) { return meshopt_encodeIndexSequence(d, n, i, c); }
void encodeFilterOct(void* d, size_t c, size_t s, int b, const float* x) { meshopt_encodeFilterOct(d, c, s, b, x); }
void encodeFilterQuat(void* d, size_t c, size_t s, int b, const float* x) { meshopt_encodeFilterQuat(d, c, s, b, x); }
void encodeFilterExp(void* d, size_t c, size_t s, int b, const float* x, int m) { meshopt_encodeFilterExp(d, c, s, b, x, m); }
