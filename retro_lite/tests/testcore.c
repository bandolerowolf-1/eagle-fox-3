/* Core libretro minimo de PRUEBA (no es un emulador). Sirve para validar el frontend. */
#include <stdint.h>
#include <string.h>
#include <stdbool.h>
#include <stddef.h>
#define API __attribute__((visibility("default")))
typedef bool (*env_t)(unsigned, void*);
typedef void (*video_t)(const void*, unsigned, unsigned, size_t);
typedef void (*asample_t)(int16_t, int16_t);
typedef size_t (*abatch_t)(const int16_t*, size_t);
typedef void (*poll_t)(void);
typedef int16_t (*input_t)(unsigned, unsigned, unsigned, unsigned);
struct info { const char *name, *ver, *ext; bool need_fullpath, block_extract; };
struct av { unsigned bw, bh, mw, mh; float ar; double fps, sr; };
struct game { const char *path; const void *data; size_t size; const char *meta; };
#define W 160
#define H 144
static env_t env; static video_t vid; static abatch_t aud; static poll_t poll_cb; static input_t inp;
static uint32_t fb[W * H];
static struct { int x, y; unsigned frame; } st = { 10, 10, 0 };
static uint8_t sram[8]; static uint8_t rom0; static unsigned sz;

API unsigned retro_api_version(void) { return 1; }
API void retro_set_environment(env_t e) {
    env = e;
    int fmt = 1; env(10, &fmt);               /* XRGB8888 */
    bool dupe = false; env(3, &dupe);
}
API void retro_set_video_refresh(video_t v) { vid = v; }
API void retro_set_audio_sample(asample_t a) { (void)a; }
API void retro_set_audio_sample_batch(abatch_t a) { aud = a; }
API void retro_set_input_poll(poll_t p) { poll_cb = p; }
API void retro_set_input_state(input_t i) { inp = i; }
API void retro_init(void) {}
API void retro_deinit(void) {}
API void retro_get_system_info(struct info *i) {
    i->name = "TestCore"; i->ver = "0.1"; i->ext = "bin|zip"; i->need_fullpath = false; i->block_extract = false;
}
API void retro_get_system_av_info(struct av *a) {
    a->bw = W; a->bh = H; a->mw = W; a->mh = H; a->ar = (float)W / H; a->fps = 60.0; a->sr = 44100.0;
}
API void retro_set_controller_port_device(unsigned p, unsigned d) { (void)p; (void)d; }
API void retro_reset(void) { st.x = 10; st.y = 10; st.frame = 0; }
API bool retro_load_game(const struct game *g) {
    if (!g || !g->data || g->size == 0) return false;
    rom0 = ((const uint8_t *)g->data)[0]; sz = (unsigned)g->size; return true;
}
API void retro_unload_game(void) {}
API unsigned retro_get_region(void) { return 0; }
API void retro_run(void) {
    poll_cb();
    if (inp(0, 1, 0, 7)) st.x += 2;   /* RIGHT */
    if (inp(0, 1, 0, 6)) st.x -= 2;   /* LEFT  */
    if (inp(0, 1, 0, 5)) st.y += 2;   /* DOWN  */
    if (inp(0, 1, 0, 4)) st.y -= 2;   /* UP    */
    if (st.x < 0) st.x = 0; if (st.x > W - 16) st.x = W - 16;
    if (st.y < 0) st.y = 0; if (st.y > H - 16) st.y = H - 16;
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++)
        fb[y * W + x] = 0xFF000000u | ((x & 255) << 16) | ((y & 255) << 8) | rom0;
    for (int y = 0; y < 16; y++) for (int x = 0; x < 16; x++)
        fb[(st.y + y) * W + st.x + x] = 0xFFFFFFFFu;
    vid(fb, W, H, W * 4);
    int16_t a[735 * 2];
    for (int i = 0; i < 735; i++) { int16_t v = ((i / 50) & 1) ? 8000 : -8000; a[2 * i] = v; a[2 * i + 1] = v; }
    aud(a, 735);
    st.frame++;
}
API size_t retro_serialize_size(void) { return sizeof st; }
API bool retro_serialize(void *d, size_t n) { if (n < sizeof st) return false; memcpy(d, &st, sizeof st); return true; }
API bool retro_unserialize(const void *d, size_t n) { if (n < sizeof st) return false; memcpy(&st, d, sizeof st); return true; }
API void *retro_get_memory_data(unsigned id) { return id == 0 ? sram : NULL; }
API size_t retro_get_memory_size(unsigned id) { return id == 0 ? sizeof sram : 0; }
API void retro_cheat_reset(void) {}
API void retro_cheat_set(unsigned i, bool e, const char *c) { (void)i; (void)e; (void)c; }
API bool retro_load_game_special(unsigned t, const struct game *g, size_t n) { (void)t; (void)g; (void)n; return false; }
