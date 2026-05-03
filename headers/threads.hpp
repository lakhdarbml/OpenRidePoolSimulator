/*
 * C++ std::thread replacement for the C pthreads-based threadpool.
 * This replaces thpool.h/thpool.c with a cross-platform solution.
 * 
 * Modified 2026: Windows-compatible threadpool using C++ std::thread.
 */

#ifndef THREADS_HPP
#define THREADS_HPP

#include <vector>
#include <thread>
#include <functional>
#include <cmath>
#include <algorithm>

struct thread_data
{
    int start;
    int end;
    void* data;
};

class Threads
{
public:
    Threads(int thread_count) : thread_count(thread_count) {}

    /*
     * auto_thread: Splits job_count items evenly across thread_count threads.
     * Each thread gets a contiguous range [start, end).
     */
    void auto_thread(int job_count, void (*function)(void*), void* data)
    {
        double jobs_per_thread = job_count / (double)thread_count;
        std::vector<thread_data> td(thread_count);
        std::vector<std::thread> workers;
        workers.reserve(thread_count);

        for (int i = 0; i < thread_count; i++)
        {
            int start = (int)std::ceil(i * jobs_per_thread);
            int end = (int)std::ceil((i + 1) * jobs_per_thread);
            if (end > job_count)
                end = job_count;
            td[i] = {start, end, data};
            if (start < end)
                workers.emplace_back(function, (void*)&td[i]);
        }

        for (auto &w : workers)
            if (w.joinable())
                w.join();
    }

    /*
     * mega_thread: Each job gets its own thread invocation (one item per thread).
     * Jobs are dispatched in batches of thread_count to avoid over-subscription.
     */
    void mega_thread(int job_count, void (*function)(void*), void* data)
    {
        std::vector<thread_data> td(job_count);
        for (int i = 0; i < job_count; i++)
            td[i] = {i, i + 1, data};

        // Process in batches of thread_count
        for (int batch_start = 0; batch_start < job_count; batch_start += thread_count)
        {
            int batch_end = std::min(batch_start + thread_count, job_count);
            std::vector<std::thread> workers;
            workers.reserve(batch_end - batch_start);

            for (int i = batch_start; i < batch_end; i++)
                workers.emplace_back(function, (void*)&td[i]);

            for (auto &w : workers)
                if (w.joinable())
                    w.join();
        }
    }

private:
    int thread_count;
};

#endif /* THREADS_HPP */

