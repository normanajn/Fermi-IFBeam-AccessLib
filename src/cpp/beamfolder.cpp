#include "ifbeam/beamfolder.hpp"
#include "ifbeam/timeutil.hpp"

#include <algorithm>
#include <cmath>
#include <cstdarg>
#include <set>
#include <sstream>

namespace fermi { namespace ifbeam {

namespace {
std::shared_ptr<Client> make_client(const std::string& url, std::shared_ptr<Client> c) {
    if (c) return c;
    ClientOptions o = options_from_env();
    if (!url.empty()) o.base_urls = {url};
    return std::make_shared<Client>(o);
}

struct Spec {
    std::string name;  // name as stored in the cache ("E:X" or "E:X[]")
    int index = -1;    // element index, -1 = first value
    bool want_time = false;
};

Spec parse_spec(std::string tok) {
    Spec s;
    size_t a = tok.find_first_not_of(" \t"), b = tok.find_last_not_of(" \t");
    tok = a == std::string::npos ? std::string() : tok.substr(a, b - a + 1);
    size_t at = tok.find('@');
    if (at != std::string::npos) { s.want_time = true; tok.erase(at, 1); }
    s.index = split_element(tok, s.name);
    if (s.name.size() > 2 && s.name.compare(s.name.size() - 2, 2, "[]") == 0 && s.index < 0 &&
        tok.find("[]") != std::string::npos)
        s.index = 0;
    return s;
}
}  // namespace

BeamFolder::BeamFolder(const std::string& bundle_name, const std::string& url, double time_width,
                       std::shared_ptr<Client> client)
    : client_(make_client(url, std::move(client))), bundle_(bundle_name), time_width_(time_width) {}

bool BeamFolder::time_eq(double x, double y) const { return std::fabs(x - y) <= epsilon_; }

void BeamFolder::fill_cache(double when) {
    if (when >= cache_start_ && when < cache_end_) return;
    // round to standard windows (as the legacy client did) so requests are cache friendly
    const double round_to = time_width_ <= 600 ? 60 : (time_width_ <= 2700 ? 900 : 3600);
    const double t0 = std::floor(when / round_to) * round_to;
    const double t1 = std::ceil((when + time_width_) / round_to) * round_to;
    values_ = client_->get_bundle_series(bundle_, format_epoch(t0), format_epoch(t1));
    std::sort(values_.begin(), values_.end(), [](const Measurement& x, const Measurement& y) {
        return x.clock_ms != y.clock_ms ? x.clock_ms < y.clock_ms : x.name < y.name;
    });
    cache_start_ = t0;
    cache_end_ = t1;
    if (values_.empty() && throw_on_empty_) {
        std::ostringstream os;
        os.precision(13);
        os << "No ifbeam data available for this time: " << when << " bundle: " << bundle_;
        throw IFBeamError(os.str());
    }
}

const Measurement* BeamFolder::find_sample(double when, const std::string& name) const {
    const Measurement* best = nullptr;
    double bd = 0;
    for (const auto& m : values_) {
        if (m.name != name) continue;
        double d = std::fabs(m.time_seconds() - when);
        if (!best || d < bd) { best = &m; bd = d; }
    }
    return best;
}

std::vector<double> BeamFolder::get_named_values(double when, const std::string& list,
                                                 std::vector<double>* times) {
    fill_cache(when);
    std::vector<double> out;
    if (times) times->clear();
    std::stringstream ss(list);
    std::string tok;
    while (std::getline(ss, tok, ',')) {
        Spec s = parse_spec(tok);
        if (s.name.empty()) continue;
        const Measurement* m = find_sample(when, s.name);
        if (!m && s.index < 0) m = find_sample(when, s.name + "[]");
        if (!m || !time_eq(m->time_seconds(), when))
            throw IFBeamError(s.name + " -- variable not found");
        size_t i = s.index < 0 ? 0 : static_cast<size_t>(s.index);
        if (i >= m->values.size()) throw IFBeamError(s.name + " -- not that many values in vector");
        out.push_back(m->values[i]);
        if (times) times->push_back(s.want_time ? m->time_seconds() : std::nan(""));
    }
    return out;
}

void BeamFolder::GetNamedData(double when, std::string list, ...) {
    std::vector<double> times;
    std::vector<double> vals = get_named_values(when, list, &times);
    std::vector<bool> want;
    {
        std::stringstream ss(list);
        std::string tok;
        while (std::getline(ss, tok, ','))
            if (!parse_spec(tok).name.empty()) want.push_back(tok.find('@') != std::string::npos);
    }
    va_list al;
    va_start(al, list);
    for (size_t i = 0; i < vals.size(); ++i) {
        double* dest = va_arg(al, double*);
        if (dest) *dest = vals[i];
        if (want[i]) {
            double* td = va_arg(al, double*);
            if (td) *td = times[i];
        }
    }
    va_end(al);
}

std::vector<double> BeamFolder::get_named_vector(double when, const std::string& variable,
                                                 double* actual_time) {
    fill_cache(when);
    std::string name = variable;
    const Measurement* m = find_sample(when, name);
    if (!m && name.find("[]") == std::string::npos) m = find_sample(when, name += "[]");
    if (!m) throw IFBeamError(variable + " -- variable not found");
    if (std::fabs(m->time_seconds() - when) > valid_window_)
        throw IFBeamError(variable + " -- only stale data found");
    if (!time_eq(m->time_seconds(), when)) throw IFBeamError(variable + " -- variable not found");
    if (actual_time) *actual_time = m->time_seconds();
    return m->values;
}

std::vector<double> BeamFolder::get_time_list(const std::string& lookfor_in) {
    std::vector<double> res;
    if (values_.empty()) return res;
    const std::string lookfor = lookfor_in.empty() ? values_.front().name : lookfor_in;
    for (const auto& m : values_)
        if (m.name == lookfor) res.push_back(m.time_seconds());
    return res;
}

std::vector<std::string> BeamFolder::get_device_list() {
    std::vector<std::string> res;
    std::set<std::string> seen;
    for (const auto& m : values_)
        if (seen.insert(m.name).second) res.push_back(m.name);
    return res;
}

// ------------------------------------------------------------- scanner ----

BeamFolderScanner::BeamFolderScanner(const std::string& bundle, double start_time,
                                     const std::string& url, std::shared_ptr<Client> client)
    : BeamFolder(bundle, url, 1200.0, std::move(client)) {
    throw_on_empty_ = false;
    fill_cache(start_time);
    const long long start_ms = static_cast<long long>(std::llround((start_time - epsilon_) * 1000.0));
    cur_ = 0;
    while (cur_ < values_.size() && values_[cur_].clock_ms < start_ms) ++cur_;
}

void BeamFolderScanner::find_data_later_than(double when) {
    const double now = now_seconds();
    double t = when;
    do {
        fill_cache(t);
        t = cache_end_ + 0.001;
    } while (values_.empty() && cache_end_ < now);
    cur_ = 0;
}

bool BeamFolderScanner::next_row(double& time, std::string& name, std::vector<double>& values) {
    const double now = now_seconds();
    while (cur_ >= values_.size()) {
        if (cache_end_ >= now) return false;
        fill_cache(cache_end_ + 0.001);
        cur_ = 0;
    }
    const Measurement& m = values_[cur_++];
    time = m.time_seconds();
    name = m.name;
    values = m.values;
    return true;
}

}} // namespace fermi::ifbeam
