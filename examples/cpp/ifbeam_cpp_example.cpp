// Protons on target over the last 10 minutes, and a legacy-style BeamFolder lookup.
//   c++ -std=c++17 ifbeam_cpp_example.cpp $(pkg-config --cflags --libs ifbeam_access)
#include <iostream>
#include <ifbeam/ifbeam.hpp>

int main() {
    using namespace fermi::ifbeam;
    Client client;  // default hosts, or $IFBEAM_URL
    Dataset tor = client.get_variable_series("E:TOR101", "e,a9", "-10m", "now");
    double pot = 0;
    for (const auto& m : tor) pot += m.value();
    std::cout << tor.size() << " spills, " << pot << " x 1e12 protons (E:TOR101)\n";

    // Bundles are stored with a delay: look 5 minutes back and use a spill the bundle holds.
    try {
        BeamFolder bf("NuMI_Muon", "", 600);
        bf.fill_cache(now_seconds() - 300);
        std::vector<double> spills = bf.get_time_list("E:TRTGTD");
        if (spills.empty()) { std::cout << "no NuMI_Muon data in the window\n"; return 0; }
        std::vector<double> t;
        auto v = bf.get_named_values(spills.front(), "E:TRTGTD@,E:HPTGT[0]", &t);
        std::cout << "E:TRTGTD=" << v[0] << " at " << format_iso_utc(t[0]) << ", E:HPTGT[0]=" << v[1] << "\n";
    } catch (const IFBeamError& e) {
        std::cerr << "BeamFolder: " << e.what() << "\n";
        return 1;
    }
    return 0;
}
