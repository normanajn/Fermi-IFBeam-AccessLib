#include "ifbeam/client.hpp"
#include "ifbeam/parse.hpp"
#include "ifbeam/timeutil.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <set>
#include <sstream>

namespace fermi { namespace ifbeam {

std::vector<std::string> default_base_urls() {
    return {"https://ifb-data.fnal.gov:8104/ifbeam", "https://dbdata3vm.fnal.gov:9443/ifbeam",
            "https://dbweb-a.fnal.gov:8443/ifbeam"};
}

static std::string getenv_str(const char* name) {
#if defined(_MSC_VER)
    char* buf = nullptr;
    size_t len = 0;
    std::string out;
    if (_dupenv_s(&buf, &len, name) == 0 && buf) { out = buf; free(buf); }
    return out;
#else
    const char* v = std::getenv(name);
    return v ? std::string(v) : std::string();
#endif
}

static std::vector<std::string> split_list(const std::string& s) {
    std::vector<std::string> out;
    std::stringstream ss(s);
    std::string item;
    while (std::getline(ss, item, ',')) {
        size_t a = item.find_first_not_of(" \t"), b = item.find_last_not_of(" \t/");
        if (a != std::string::npos) out.push_back(item.substr(a, b - a + 1));
    }
    return out;
}

ClientOptions options_from_env(ClientOptions o) {
    std::string v;
    if (!(v = getenv_str("IFBEAM_URL")).empty()) o.base_urls = split_list(v);
    if (!(v = getenv_str("IFBEAM_TIMEOUT")).empty()) o.timeout_seconds = std::atof(v.c_str());
    if (!(v = getenv_str("IFBEAM_RETRIES")).empty()) o.retries = std::atoi(v.c_str());
    if (!(v = getenv_str("IFBEAM_CA_BUNDLE")).empty()) o.ca_bundle = v;
    if (!(v = getenv_str("IFBEAM_NAIVE_TZ")).empty()) o.naive_zone = naive_zone_from_string(v);
    return o;
}

int split_element(const std::string& var, std::string& request_name) {
    request_name = var;
    size_t lb = var.rfind('[');
    if (lb == std::string::npos || var.back() != ']') return -1;
    std::string idx = var.substr(lb + 1, var.size() - lb - 2);
    request_name = var.substr(0, lb) + "[]";
    if (idx.empty()) return -1;
    for (char c : idx)
        if (c < '0' || c > '9') throw IFBeamError("bad element index in '" + var + "'");
    return std::atoi(idx.c_str());
}

static void select_element(Dataset& d, int idx, const std::string& display) {
    if (idx < 0) return;
    for (auto& m : d) {
        double v = static_cast<size_t>(idx) < m.values.size() ? m.values[idx] : std::nan("");
        m.values.assign(1, v);
        m.name = display;
    }
}

Client::Client(ClientOptions opts, std::shared_ptr<Transport> transport)
    : opts_(std::move(opts)), transport_(std::move(transport)) {
    if (opts_.base_urls.empty()) opts_.base_urls = default_base_urls();
    for (auto& u : opts_.base_urls)
        while (!u.empty() && u.back() == '/') u.pop_back();
    if (opts_.timeout_seconds <= 0) opts_.timeout_seconds = 60.0;
    if (opts_.retries < 0) opts_.retries = 0;
    if (!transport_) transport_ = make_curl_transport(opts_.ca_bundle, opts_.verify_tls);
}

std::string Client::raw_get(const std::string& path,
                            const std::vector<std::pair<std::string, std::string>>& params) const {
    std::string query;
    for (const auto& kv : params) {
        query += query.empty() ? "?" : "&";
        query += url_encode(kv.first) + "=" + url_encode(kv.second);
    }
    std::string p = path;
    while (!p.empty() && p.front() == '/') p.erase(0, 1);
    std::string failures;
    for (const auto& base : opts_.base_urls) {
        const std::string url = base + "/" + p + query;
        for (int attempt = 0; attempt <= opts_.retries; ++attempt) {
            HttpResponse r;
            try {
                r = transport_->get(url, opts_.timeout_seconds, opts_.user_agent);
            } catch (const TransportError& e) {
                failures += std::string("\n  ") + e.what();
                continue;
            }
            if (r.status == 200) return r.body;
            if (r.status == 502 || r.status == 503 || r.status == 504) {
                failures += "\n  HTTP " + std::to_string(r.status) + " from " + url;
                continue;
            }
            if (r.status == 400 || r.status == 404) {
                std::string lb = r.body;
                std::transform(lb.begin(), lb.end(), lb.begin(), ::tolower);
                if (lb.find("not found") != std::string::npos || r.status == 404)
                    throw NotFound(r.status, r.body, url);
            }
            throw HTTPError(r.status, r.body, url);
        }
    }
    throw TransportError("all IFBeam hosts failed:" + failures);
}

Measurement Client::get_variable(const std::string& var, const std::string& event,
                                 const std::string& t) const {
    std::string req;
    int idx = split_element(var, req);
    std::vector<std::pair<std::string, std::string>> p = {{"v", req}, {"e", event}};
    if (!t.empty()) p.emplace_back("t", format_epoch(resolve_time(t)));
    p.emplace_back("f", "xml");
    Dataset d = parse_xml(raw_get("data/data", p));
    if (d.empty()) throw IFBeamError("no data for " + var + " on event " + event);
    select_element(d, idx, var);
    return d.front();
}

Dataset Client::series_(const std::vector<std::pair<std::string, std::string>>& fixed, double t0,
                        double t1, double chunk) const {
    Dataset out;
    if (t1 <= t0) return out;
    if (chunk <= 0) chunk = t1 - t0;
    std::set<std::pair<long long, std::string>> seen;
    for (double a = t0; a < t1; a += chunk) {
        double b = std::min(a + chunk, t1);
        auto p = fixed;
        p.emplace_back("t0", format_epoch(a));
        p.emplace_back("t1", format_epoch(b));
        p.emplace_back("f", "csv");
        Dataset part = parse_csv(raw_get("data/data", p));
        for (auto& m : part)
            if (seen.emplace(m.clock_ms, m.name).second) out.push_back(std::move(m));
    }
    return out;
}

Dataset Client::get_variable_series(const std::string& var, const std::string& event,
                                    const std::string& t0, const std::string& t1,
                                    double chunk_seconds) const {
    std::string req;
    int idx = split_element(var, req);
    const double now = now_seconds();
    Dataset d = series_({{"v", req}, {"e", event}}, resolve_time(t0, now), resolve_time(t1, now),
                        chunk_seconds > 0 ? chunk_seconds : opts_.variable_chunk_seconds);
    select_element(d, idx, var);
    return d;
}

Dataset Client::get_bundle(const std::string& bundle, const std::string& t) const {
    std::vector<std::pair<std::string, std::string>> p = {{"b", bundle}};
    if (!t.empty()) p.emplace_back("t", format_epoch(resolve_time(t)));
    p.emplace_back("f", "csv");
    return parse_csv(raw_get("data/data", p));
}

Dataset Client::get_bundle_series(const std::string& bundle, const std::string& t0,
                                  const std::string& t1, double chunk_seconds) const {
    const double now = now_seconds();
    return series_({{"b", bundle}}, resolve_time(t0, now), resolve_time(t1, now),
                   chunk_seconds > 0 ? chunk_seconds : opts_.bundle_chunk_seconds);
}

Dataset Client::get_event_snapshot(const std::string& event, const std::string& t) const {
    std::vector<std::pair<std::string, std::string>> p = {{"e", event}};
    if (!t.empty()) p.emplace_back("t", format_epoch(resolve_time(t)));
    p.emplace_back("f", "csv");
    Dataset d = parse_csv(raw_get("data/data", p));
    for (auto& m : d) m.event = event;
    return d;
}

long long Client::last_event_time(const std::string& event) const {
    return parse_last_event_time(raw_get("data/last_event_time", {{"event", event}}));
}

}} // namespace fermi::ifbeam
