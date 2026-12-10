/* C API for the IFBeam data access library. A client may be shared between
 * threads (each request uses its own libcurl handle); ifb_last_error() and
 * ifb_last_http_status() are thread-local. See ifbeam_c(3). */
#ifndef IFBEAM_C_H
#define IFBEAM_C_H
#include <stddef.h>
#include "ifbeam/export.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct ifb_client ifb_client;
typedef struct ifb_dataset ifb_dataset;

/* base_urls: comma-separated list, or NULL for the defaults / $IFBEAM_URL.
 * timeout_seconds <= 0 selects the default (60 s). Returns NULL on error. */
IFBEAM_API ifb_client* ifb_client_new(const char* base_urls, double timeout_seconds);
/* As ifb_client_new, plus the zone for ISO times without an offset:
 * "UTC", "America/Chicago" or "US/Central"; NULL = $IFBEAM_NAIVE_TZ or America/Chicago. */
IFBEAM_API ifb_client* ifb_client_new_ex(const char* base_urls, double timeout_seconds,
                                         const char* naive_tz);
IFBEAM_API void ifb_client_free(ifb_client* c);

/* Times are strings accepted by the C++ parse_time(): epoch seconds, ISO-8601
 * (offset-less = the client's naive zone), "now", "today", "-5m", "now-1h30m", ...
 * NULL t means "latest". Return NULL on error. */
IFBEAM_API ifb_dataset* ifb_get_variable(ifb_client* c, const char* var, const char* event, const char* t);
IFBEAM_API ifb_dataset* ifb_get_variable_series(ifb_client* c, const char* var, const char* event,
                                                const char* t0, const char* t1);
IFBEAM_API ifb_dataset* ifb_get_bundle(ifb_client* c, const char* bundle, const char* t);
IFBEAM_API ifb_dataset* ifb_get_bundle_series(ifb_client* c, const char* bundle,
                                              const char* t0, const char* t1);
IFBEAM_API ifb_dataset* ifb_get_event_snapshot(ifb_client* c, const char* event, const char* t);
/* Epoch ms of the newest event, or -1 on error. */
IFBEAM_API long long ifb_last_event_time(ifb_client* c, const char* event);

IFBEAM_API size_t ifb_dataset_count(const ifb_dataset* d);
IFBEAM_API long long ifb_dataset_clock(const ifb_dataset* d, size_t i);      /* epoch ms */
IFBEAM_API const char* ifb_dataset_name(const ifb_dataset* d, size_t i);
IFBEAM_API const char* ifb_dataset_event(const ifb_dataset* d, size_t i);
IFBEAM_API const char* ifb_dataset_units(const ifb_dataset* d, size_t i);
IFBEAM_API size_t ifb_dataset_nvalues(const ifb_dataset* d, size_t i);
IFBEAM_API double ifb_dataset_value(const ifb_dataset* d, size_t i, size_t j); /* NaN if out of range */
IFBEAM_API void ifb_dataset_free(ifb_dataset* d);

/* Message of the last failure on this thread ("" if none). */
IFBEAM_API const char* ifb_last_error(void);
/* HTTP status of the last failure (0 if not an HTTP error). */
IFBEAM_API long ifb_last_http_status(void);
IFBEAM_API const char* ifb_version(void);

#ifdef __cplusplus
}
#endif
#endif
