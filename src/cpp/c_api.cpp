#include "ifbeam/ifbeam_c.h"
#include "ifbeam/client.hpp"

#include <cmath>
#include <memory>
#include <string>

using namespace fermi::ifbeam;

struct ifb_client { std::unique_ptr<Client> c; };
struct ifb_dataset { Dataset d; };

namespace {
thread_local std::string g_err;
thread_local long g_status = 0;

template <class F>
auto guard(F&& f, decltype(f()) fail) -> decltype(f()) {
    g_err.clear();
    g_status = 0;
    try {
        return f();
    } catch (const HTTPError& e) {
        g_err = e.what(); g_status = e.status();
    } catch (const std::exception& e) {
        g_err = e.what();
    } catch (...) {
        g_err = "unknown error";
    }
    return fail;
}

const char* s(const char* p) { return p ? p : ""; }

ifb_dataset* wrap(Dataset d) { return new ifb_dataset{std::move(d)}; }
}  // namespace

extern "C" {

ifb_client* ifb_client_new(const char* base_urls, double timeout) {
    return ifb_client_new_ex(base_urls, timeout, nullptr);
}

ifb_client* ifb_client_new_ex(const char* base_urls, double timeout, const char* naive_tz) {
    return guard([&]() -> ifb_client* {
        ClientOptions o = options_from_env();
        if (base_urls && *base_urls) {
            o.base_urls.clear();
            std::string list(base_urls), item;
            size_t p = 0;
            while (p <= list.size()) {
                size_t q = list.find(',', p);
                if (q == std::string::npos) q = list.size();
                item = list.substr(p, q - p);
                if (!item.empty()) o.base_urls.push_back(item);
                p = q + 1;
            }
        }
        if (timeout > 0) o.timeout_seconds = timeout;
        if (naive_tz && *naive_tz) o.naive_zone = naive_zone_from_string(naive_tz);
        return new ifb_client{std::unique_ptr<Client>(new Client(o))};
    }, nullptr);
}

void ifb_client_free(ifb_client* c) { delete c; }

ifb_dataset* ifb_get_variable(ifb_client* c, const char* v, const char* e, const char* t) {
    return guard([&]() -> ifb_dataset* { return wrap(Dataset{c->c->get_variable(s(v), s(e), s(t))}); }, nullptr);
}
ifb_dataset* ifb_get_variable_series(ifb_client* c, const char* v, const char* e, const char* t0, const char* t1) {
    return guard([&]() -> ifb_dataset* { return wrap(c->c->get_variable_series(s(v), s(e), s(t0), s(t1))); }, nullptr);
}
ifb_dataset* ifb_get_bundle(ifb_client* c, const char* b, const char* t) {
    return guard([&]() -> ifb_dataset* { return wrap(c->c->get_bundle(s(b), s(t))); }, nullptr);
}
ifb_dataset* ifb_get_bundle_series(ifb_client* c, const char* b, const char* t0, const char* t1) {
    return guard([&]() -> ifb_dataset* { return wrap(c->c->get_bundle_series(s(b), s(t0), s(t1))); }, nullptr);
}
ifb_dataset* ifb_get_event_snapshot(ifb_client* c, const char* e, const char* t) {
    return guard([&]() -> ifb_dataset* { return wrap(c->c->get_event_snapshot(s(e), s(t))); }, nullptr);
}
long long ifb_last_event_time(ifb_client* c, const char* e) {
    return guard([&]() -> long long { return c->c->last_event_time(s(e)); }, -1LL);
}

size_t ifb_dataset_count(const ifb_dataset* d) { return d ? d->d.size() : 0; }
long long ifb_dataset_clock(const ifb_dataset* d, size_t i) {
    return d && i < d->d.size() ? d->d[i].clock_ms : -1;
}
const char* ifb_dataset_name(const ifb_dataset* d, size_t i) {
    return d && i < d->d.size() ? d->d[i].name.c_str() : "";
}
const char* ifb_dataset_event(const ifb_dataset* d, size_t i) {
    return d && i < d->d.size() ? d->d[i].event.c_str() : "";
}
const char* ifb_dataset_units(const ifb_dataset* d, size_t i) {
    return d && i < d->d.size() ? d->d[i].units.c_str() : "";
}
size_t ifb_dataset_nvalues(const ifb_dataset* d, size_t i) {
    return d && i < d->d.size() ? d->d[i].values.size() : 0;
}
double ifb_dataset_value(const ifb_dataset* d, size_t i, size_t j) {
    if (!d || i >= d->d.size() || j >= d->d[i].values.size()) return std::nan("");
    return d->d[i].values[j];
}
void ifb_dataset_free(ifb_dataset* d) { delete d; }

const char* ifb_last_error(void) { return g_err.c_str(); }
long ifb_last_http_status(void) { return g_status; }
const char* ifb_version(void) { return IFBEAM_VERSION_STRING; }

}  // extern "C"
