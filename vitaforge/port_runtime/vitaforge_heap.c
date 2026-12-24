/* How much memory a drafted game gets. SPDX-License-Identifier: MIT
 *
 * newlib reads this when the game starts and uses 128 MB without it. It is weak, so a game that sets its own
 * _newlib_heap_size_user keeps it.
 */
#ifndef VFD_HEAP_MB
#define VFD_HEAP_MB 192
#endif

__attribute__((weak)) unsigned int _newlib_heap_size_user = VFD_HEAP_MB * 1024u * 1024u;
