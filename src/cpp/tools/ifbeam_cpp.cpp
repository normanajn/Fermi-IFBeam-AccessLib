// ifbeam-cpp: command-line client built on the C++ library.
// Precedence: command line > environment (IFBEAM_URL, IFBEAM_TIMEOUT) > defaults.
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <map>
#include <string>
#include <vector>

#include "ifbeam/ifbeam.hpp"

using namespace fermi::ifbeam;

static void usage(std::ostream& os) {
    os << "usage: ifbeam-cpp [options] <command> <args>\n"
          "commands:\n"
          "  var <device> <event>   one device (single time with --t, interval with --t0/--t1)\n"
          "  bundle <bundle>        a bundle (snapshot, or interval with --t0/--t1)\n"
          "  event <event>          every device read on an event (snapshot)\n"
          "  last <event>           time of the newest stored event\n"
          "options:\n"
          "  --t TIME               single time (default: latest)\n"
          "  --t0 TIME --t1 TIME    interval (t1 defaults to now)\n"
          "  --format csv|json      output format (default csv)\n"
          "  --url URL[,URL...]     base URL(s) ($IFBEAM_URL)\n"
          "  --timeout SECONDS      per-request timeout ($IFBEAM_TIMEOUT, default 60)\n"
          "  --chunk SECONDS        interval request size\n"
          "  --naive-tz ZONE        zone of ISO times without offset: America/Chicago (default),\n"
          "                         US/Central or UTC ($IFBEAM_NAIVE_TZ)\n"
          "  -h, --help             this help;  -V, --version\n"
          "TIME: epoch seconds, ISO-8601 (with Z/offset, or naive = --naive-tz), now, today,\n"
          "      yesterday, -30s, -5m, -2h, -3d, -1h30m, now-10m\n";
}

static std::string json_str(const std::string& s) {
    std::string o = "\"";
    for (char c : s) {
        if (c == '"' || c == '\\') { o += '\\'; o += c; }
        else if (static_cast<unsigned char>(c) < 0x20) { char b[8]; std::snprintf(b, sizeof b, "\\u%04x", c); o += b; }
        else o += c;
    }
    return o + "\"";
}

static std::string num(double v) {
    if (!std::isfinite(v)) return "null";
    char b[40];
    std::snprintf(b, sizeof b, "%.17g", v);
    return b;
}

static void print(const Dataset& d, const std::string& fmt) {
    if (fmt == "json") {
        std::cout << "[";
        for (size_t i = 0; i < d.size(); ++i) {
            const auto& m = d[i];
            std::cout << (i ? ",\n " : "\n ") << "{\"event\":" << json_str(m.event) << ",\"name\":" << json_str(m.name)
                      << ",\"clock_ms\":" << m.clock_ms << ",\"time\":" << json_str(format_iso_utc(m.time_seconds()))
                      << ",\"units\":" << json_str(m.units) << ",\"values\":[";
            for (size_t j = 0; j < m.values.size(); ++j) std::cout << (j ? "," : "") << num(m.values[j]);
            std::cout << "]}";
        }
        std::cout << "\n]\n";
    } else {
        std::cout << "event,name,clock_ms,time_utc,units,values\n";
        for (const auto& m : d) {
            std::cout << '"' << m.event << "\"," << m.name << ',' << m.clock_ms << ','
                      << format_iso_utc(m.time_seconds()) << ',' << m.units;
            for (double v : m.values) std::cout << ',' << num(v);
            std::cout << '\n';
        }
    }
}

int main(int argc, char** argv) {
    std::map<std::string, std::string> opt;
    std::vector<std::string> pos;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "-h" || a == "--help") { usage(std::cout); return 0; }
        if (a == "-V" || a == "--version") { std::cout << "ifbeam-cpp " IFBEAM_VERSION_STRING "\n"; return 0; }
        if (a.rfind("--", 0) == 0) {
            std::string key = a.substr(2), val;
            size_t eq = key.find('=');
            if (eq != std::string::npos) { val = key.substr(eq + 1); key = key.substr(0, eq); }
            else if (i + 1 < argc) val = argv[++i];
            else { std::cerr << "ifbeam-cpp: option --" << key << " needs a value\n"; return 2; }
            static const char* known[] = {"t", "t0", "t1", "format", "url", "timeout", "chunk", "naive-tz"};
            bool ok = false;
            for (auto k : known) ok = ok || key == k;
            if (!ok) { std::cerr << "ifbeam-cpp: unknown option --" << key << "\n"; usage(std::cerr); return 2; }
            opt[key] = val;
        } else {
            pos.push_back(a);
        }
    }
    if (pos.empty()) { usage(std::cerr); return 2; }
    const std::string fmt = opt.count("format") ? opt["format"] : "csv";
    if (fmt != "csv" && fmt != "json") { std::cerr << "ifbeam-cpp: --format must be csv or json\n"; return 2; }

    ClientOptions o;
    try {
        o = options_from_env();
    } catch (const std::exception& e) {
        std::cerr << "ifbeam-cpp: environment: " << e.what() << "\n";
        return 2;
    }
    if (opt.count("url")) {
        o.base_urls.clear();
        std::string l = opt["url"];
        size_t p = 0;
        while (p <= l.size()) {
            size_t q = l.find(',', p);
            if (q == std::string::npos) q = l.size();
            if (q > p) o.base_urls.push_back(l.substr(p, q - p));
            p = q + 1;
        }
    }
    if (opt.count("timeout")) o.timeout_seconds = std::atof(opt["timeout"].c_str());
    try {
        if (opt.count("naive-tz")) o.naive_zone = naive_zone_from_string(opt["naive-tz"]);
    } catch (const std::exception& e) { std::cerr << "ifbeam-cpp: " << e.what() << "\n"; return 2; }
    const double chunk = opt.count("chunk") ? std::atof(opt["chunk"].c_str()) : 0.0;

    try {
        Client c(o);
        const std::string& cmd = pos[0];
        const bool interval = opt.count("t0") > 0;
        const std::string t1 = opt.count("t1") ? opt["t1"] : "now";
        if (cmd == "var" && pos.size() == 3) {
            if (interval) print(c.get_variable_series(pos[1], pos[2], opt["t0"], t1, chunk), fmt);
            else print(Dataset{c.get_variable(pos[1], pos[2], opt.count("t") ? opt["t"] : "")}, fmt);
        } else if (cmd == "bundle" && pos.size() == 2) {
            if (interval) print(c.get_bundle_series(pos[1], opt["t0"], t1, chunk), fmt);
            else print(c.get_bundle(pos[1], opt.count("t") ? opt["t"] : ""), fmt);
        } else if (cmd == "event" && pos.size() == 2) {
            print(c.get_event_snapshot(pos[1], opt.count("t") ? opt["t"] : ""), fmt);
        } else if (cmd == "last" && pos.size() == 2) {
            long long ms = c.last_event_time(pos[1]);
            if (fmt == "json")
                std::cout << "{\"event\":" << json_str(pos[1]) << ",\"clock_ms\":" << ms << ",\"time\":"
                          << json_str(format_iso_utc(ms / 1000.0)) << "}\n";
            else
                std::cout << "event,clock_ms,time_utc\n\"" << pos[1] << "\"," << ms << ',' << format_iso_utc(ms / 1000.0) << '\n';
        } else {
            usage(std::cerr);
            return 2;
        }
    } catch (const NotFound& e) {
        std::cerr << "ifbeam-cpp: not found: " << e.body() << "\n";
        return 3;
    } catch (const std::exception& e) {
        std::cerr << "ifbeam-cpp: " << e.what() << "\n";
        return 1;
    }
    return 0;
}
