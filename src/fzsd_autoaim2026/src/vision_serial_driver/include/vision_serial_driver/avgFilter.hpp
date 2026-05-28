#ifndef RM_CPP_AVGFILTER_HPP
#define RM_CPP_AVGFILTER_HPP
#include <vector>

class avgFilter {
private:
    std::vector<double> buffer;
    double avg = 0;
public:
    size_t Size;
    void update(double data) {
        if (buffer.size() == Size) {
            // Save old value before erase — indices shift after removal.
            double old = buffer.front();
            buffer.erase(buffer.begin());
            buffer.emplace_back(data);
            avg += (data - old) / static_cast<double>(Size);
        } else {
            buffer.emplace_back(data);
            double n = static_cast<double>(buffer.size());
            avg = avg * (n - 1.0) / n + data / n;
        }
    }
    void get_avg(double &data) const {
        data = avg;
    }
    bool empty() const { return buffer.empty(); }
    size_t count() const { return buffer.size(); }
};

#endif //RM_CPP_AVGFILTER_HPP
