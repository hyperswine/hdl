#include <qemu-plugin.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;
typedef struct {
  uint32_t pc, raw, addr;
} Row;
static Row cur;
static FILE *out;
// Single-hart RV32 only. Emit the previous row after its memory callback.
static unsigned start;
static uint64_t n, limit;
static GPtrArray *rows;
static void flush(void *unused) { g_ptr_array_set_size(rows, 0); }
static void exec_cb(unsigned cpu, void *p) {
  if (cpu || n > limit)
    return;
  Row *r = p;
  if (!n && r->pc != start)
    return;
  if (n++ && fwrite(&cur, sizeof cur, 1, out) != 1)
    abort();
  cur = *r;
  if (n > limit)
    fflush(out);
}
static void mem_cb(unsigned cpu, qemu_plugin_meminfo_t info, uint64_t addr,
                   void *p) {
  if (!cpu)
    cur.addr = addr;
}
static void trans(struct qemu_plugin_tb *tb, void *data) {
  for (size_t i = 0; i < qemu_plugin_tb_n_insns(tb); ++i) {
    struct qemu_plugin_insn *ins = qemu_plugin_tb_get_insn(tb, i);
    Row *r = g_new0(Row, 1);
    g_ptr_array_add(rows, r);
    r->pc = qemu_plugin_insn_vaddr(ins);
    qemu_plugin_insn_data(ins, &r->raw, sizeof r->raw);
    qemu_plugin_register_vcpu_insn_exec_cb(ins, exec_cb, QEMU_PLUGIN_CB_NO_REGS,
                                           r);
    qemu_plugin_register_vcpu_mem_cb(ins, mem_cb, QEMU_PLUGIN_CB_NO_REGS,
                                     QEMU_PLUGIN_MEM_RW, r);
  }
}
static void done(void *p) {
  if (n > limit)
    fprintf(stderr, "Trace reached row limit, guest continued.\n");
  if (n && n <= limit)
    fwrite(&cur, sizeof cur, 1, out);
  if (fclose(out) || !n)
    abort();
  g_ptr_array_free(rows, TRUE);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,
                                           const qemu_info_t *info, int argc,
                                           char **argv) {
  if (argc != 3 || strncmp(argv[0], "o=", 2) || strncmp(argv[1], "s=", 2) ||
      strncmp(argv[2], "n=", 2))
    return -1;
  rows = g_ptr_array_new_with_free_func(g_free);
  qemu_plugin_register_flush_cb(id, flush, NULL);
  out = fopen(argv[0] + 2, "wb");
  start = strtoul(argv[1] + 2, 0, 16);
  limit = strtoull(argv[2] + 2, NULL, 10);
  if (!out)
    return -1;
  qemu_plugin_register_vcpu_tb_trans_cb(id, trans, 0);
  qemu_plugin_register_atexit_cb(id, done, 0);
  return 0;
}
