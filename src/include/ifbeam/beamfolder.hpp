// BeamFolder / BeamFolderScanner: drop-in successors of the classes in the
// legacy fnal-fife/ifbeam package, built on Client. Both the legacy method
// names (GetNamedData, ...) and snake_case names are provided.
#ifndef IFBEAM_BEAMFOLDER_HPP
#define IFBEAM_BEAMFOLDER_HPP
#include <memory>
#include <string>
#include <vector>
#include "ifbeam/client.hpp"

namespace fermi { namespace ifbeam {

class IFBEAM_API BeamFolder {
public:
    // url: a base URL ("https://host:port/ifbeam"); empty = library defaults.
    // time_width: seconds of data fetched per cache fill (legacy default 1200).
    explicit BeamFolder(const std::string& bundle_name, const std::string& url = "",
                        double time_width = 1200.0, std::shared_ptr<Client> client = nullptr);
    virtual ~BeamFolder() = default;

    void fill_cache(double when);

    // Values of a comma-separated variable list at `when`.
    // "E:X[3]" picks element 3 of E:X[]; an '@' in a name ("E:X@" / "E:X@[3]")
    // also returns the sample time in *times (one entry per variable, NaN when not requested).
    std::vector<double> get_named_values(double when, const std::string& variable_list,
                                         std::vector<double>* times = nullptr);
    // Every element of `variable` (with or without "[]").
    std::vector<double> get_named_vector(double when, const std::string& variable,
                                         double* actual_time = nullptr);
    std::vector<double> get_time_list(const std::string& lookfor = "");
    std::vector<std::string> get_device_list();

    void set_epsilon(double e) { epsilon_ = e; }
    double epsilon() const { return epsilon_; }
    void set_valid_window(double w) { valid_window_ = w; }
    double valid_window() const { return valid_window_; }
    double cache_start() const { return cache_start_; }
    double cache_end() const { return cache_end_; }
    const Dataset& cache() const { return values_; }
    bool time_eq(double x, double y) const;

    // ---- legacy names -------------------------------------------------
    void FillCache(double t) { fill_cache(t); }
    // Varargs: one double* per variable, plus one more double* (time) for names with '@'.
    void GetNamedData(double from_time, std::string variable_list, ...);
    std::vector<double> GetNamedVector(double when, std::string variable_name,
                                       double* actual_time = nullptr) {
        return get_named_vector(when, variable_name, actual_time);
    }
    double GetCacheStartTime() { return cache_start_; }
    double GetCacheEndTime() { return cache_end_; }
    std::vector<double> GetTimeList(std::string lookfor = "") { return get_time_list(lookfor); }
    std::vector<std::string> GetDeviceList() { return get_device_list(); }
    void setValidWindow(double w) { valid_window_ = w; }
    double getValidWindow() { return valid_window_; }

protected:
    const Measurement* find_sample(double when, const std::string& name) const;
    std::shared_ptr<Client> client_;
    std::string bundle_;
    double time_width_;
    double cache_start_ = 0.0, cache_end_ = 0.0;
    double valid_window_ = 120.0;
    double epsilon_ = 0.125;
    bool throw_on_empty_ = true;
    Dataset values_;   // sorted by (clock, name)
};

class IFBEAM_API BeamFolderScanner : public BeamFolder {
public:
    BeamFolderScanner(const std::string& bundle, double start_time, const std::string& url = "",
                      std::shared_ptr<Client> client = nullptr);
    // Next row in time order; false once data runs out before "now".
    bool next_row(double& time, std::string& name, std::vector<double>& values);
    int NextDataRow(double& time, std::string& name, std::vector<double>& values) {
        return next_row(time, name, values) ? 1 : 0;
    }
    void find_data_later_than(double when);
private:
    std::size_t cur_ = 0;
};

}} // namespace fermi::ifbeam

// Legacy namespace so old code ("using namespace ifbeam_ns;") keeps compiling.
namespace ifbeam_ns {
using fermi::ifbeam::BeamFolder;
using fermi::ifbeam::BeamFolderScanner;
using WebAPIException = fermi::ifbeam::IFBeamError;
}
#endif
