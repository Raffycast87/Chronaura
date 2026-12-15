#include "dsp.hpp"
#include <cstdio>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

int main() {
    const std::string path = (std::filesystem::temp_directory_path() /
        ("chronaura_test_eq_" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()) + ".caeq")).string();
    {
        std::ofstream out(path);
        out << "CHRONAURAEQ\n"
               "version=1\n"
               "name=ChronAura Manual EQ\n"
               "sample_rate=44100\n"
               "source=Phase 5 offline candidate round-trip fixture\n"
               "band=peaking,1000,3,0.707\n"
               "band=highpass,30,0,0.707\n"
               "band=highshelf,10000,-1.5,0.8\n";
    }
    ca::EqChain eq;
    std::string error;
    if (!eq.load_caeq(path, 44100, error)) {
        std::cerr << "CAEQ valid fixture rejected: " << error << "\n";
        std::remove(path.c_str());
        return 1;
    }
    const auto response = eq.curve_db({20.0, 30.0, 1000.0, 10000.0, 20000.0}, 44100.0);
    if (eq.bq.size() != 3 || response.size() != 5) {
        std::cerr << "CAEQ band count/response size mismatch\n";
        std::remove(path.c_str());
        return 2;
    }
    if (!(response[2] > 2.5 && response[2] < 3.5)) {
        std::cerr << "peaking CAEQ gain response outside expected tolerance\n";
        std::remove(path.c_str());
        return 3;
    }
    for (double value : response) {
        if (!std::isfinite(value)) {
            std::cerr << "CAEQ response contains non-finite value\n";
            std::remove(path.c_str());
            return 3;
        }
    }
    if (eq.load_caeq(path, 48000, error)) {
        std::cerr << "accepted incompatible sample rate\n";
        std::remove(path.c_str());
        return 5;
    }
    {
        std::ofstream out(path);
        out << "CHRONAURAEQ\nname=Test EQ\nsample_rate=44100\nband=peaking,1000Hz,3,0.707\n";
    }
    if (eq.load_caeq(path, 44100, error)) {
        std::cerr << "accepted coefficient with trailing text\n";
        std::remove(path.c_str());
        return 6;
    }
    std::remove(path.c_str());
    std::cout << "PASS CAEQ parser round-trip subset: peaking/highpass/highshelf, finite response, sample-rate and strict numeric guards\n";
    return 0;
}
