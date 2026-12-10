/* Print the last 30 s of the NuMI toroid E:TOR101 with the C API.
 *   cc ifbeam_c_example.c $(pkg-config --cflags --libs ifbeam_access) -o ifbeam_c_example */
#include <stdio.h>
#include <ifbeam/ifbeam_c.h>

int main(void) {
    ifb_client* c = ifb_client_new(NULL, 30.0);
    if (!c) { fprintf(stderr, "client: %s\n", ifb_last_error()); return 1; }
    ifb_dataset* d = ifb_get_variable_series(c, "E:TOR101", "e,a9", "-30s", "now");
    if (!d) { fprintf(stderr, "query: %s (HTTP %ld)\n", ifb_last_error(), ifb_last_http_status()); ifb_client_free(c); return 1; }
    for (size_t i = 0; i < ifb_dataset_count(d); ++i)
        printf("%lld %s %g %s\n", ifb_dataset_clock(d, i), ifb_dataset_name(d, i),
               ifb_dataset_value(d, i, 0), ifb_dataset_units(d, i));
    ifb_dataset_free(d);
    ifb_client_free(c);
    return 0;
}
