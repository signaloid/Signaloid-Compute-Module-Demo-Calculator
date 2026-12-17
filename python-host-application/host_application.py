#!/usr/bin/env python -u
# PYTHON_ARGCOMPLETE_OK

#   Copyright (c) 2026, Signaloid.
#
#   Permission is hereby granted, free of charge, to any person obtaining a
#   copy of this software and associated documentation files (the "Software"),
#   to deal in the Software without restriction, including without limitation
#   the rights to use, copy, modify, merge, publish, distribute, sublicense,
#   and/or sell copies of the Software, and to permit persons to whom the
#   Software is furnished to do so, subject to the following conditions:
#
#   The above copyright notice and this permission notice shall be included in
#   all copies or substantial portions of the Software.
#
#   THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
#   IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
#   FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
#   AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
#   LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
#   FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
#   DEALINGS IN THE SOFTWARE.


import argparse
import signal
import sys
from enum import IntEnum

import argcomplete
from app_helpers import (
    benchmark_args,
    compute_module_args,
    create_input_buffer,
    deinit_compute_module,
    encode_command_register,
    init_compute_module,
    parse_output_buffer,
    print_output_values,
    run_and_get_results,
    run_and_measure_device,
    sigint_handler,
    unpack_floats,
    write_benchmark_json,
)


class Commands(IntEnum):
    CalculateNoCommand = 0
    add = 1
    sub = 2
    mul = 3
    div = 4
    sample = 5


def parse_arguments(
    explicit_args: list[str] | None = None,
):
    parser = argparse.ArgumentParser(
        description="Host application for the Signaloid C0 compute modules "
        "calculator demo"
    )

    compute_module_args(parser=parser)

    # The device turns a plain number into Gauss(value, 0.1) (main.c).
    ARGUMENT_HELP = (
        "X.Y(Z) uniform distribution, plain number (a Gaussian with "
        "standard deviation 0.1 on the device), or Ux-String"
    )

    subparsers = parser.add_subparsers(
        dest="command",
        help="Commands",
    )

    # Subparser for "add" command (requires two uncertainty values)
    parser_add = subparsers.add_parser(
        Commands.add.name,
        help="Add two uniform distributions X, Y",
    )
    parser_add.add_argument("argument_a", type=str, help=ARGUMENT_HELP)
    parser_add.add_argument("argument_b", type=str, help=ARGUMENT_HELP)

    # Subparser for "sub" command (requires two uncertainty values)
    parser_sub = subparsers.add_parser(
        Commands.sub.name, help="Subtract two uniform distributions X, Y"
    )
    parser_sub.add_argument("argument_a", type=str, help=ARGUMENT_HELP)
    parser_sub.add_argument("argument_b", type=str, help=ARGUMENT_HELP)

    # Subparser for "mul" command (requires two uniform distributions X, Y)
    parser_mul = subparsers.add_parser(
        Commands.mul.name, help="Multiply two uniform distributions X, Y"
    )
    parser_mul.add_argument("argument_a", type=str, help=ARGUMENT_HELP)
    parser_mul.add_argument("argument_b", type=str, help=ARGUMENT_HELP)

    # Subparser for "div" command (requires two uniform distributions X, Y)
    parser_div = subparsers.add_parser(
        Commands.div.name, help="Divide two uniform distributions X, Y"
    )
    parser_div.add_argument("argument_a", type=str, help=ARGUMENT_HELP)
    parser_div.add_argument("argument_b", type=str, help=ARGUMENT_HELP)

    # Subparser for "get" command (requires one positive integer argument)
    parser_sample = subparsers.add_parser(
        Commands.sample.name,
        help="Get samples from example built-in distribution",
    )
    parser_sample.add_argument(
        "--count",
        type=int,
        default=1,
        help="Sample count, maximum of 512 samples. Default: 1",
    )

    parser.add_argument(
        "--skip-printing-results",
        action="store_true",
        help="Skip printing the resulting Ux-Strings. "
        "Useful when benchmarking.",
        default=False,
        required=False,
    )

    parser.add_argument(
        "--skip-plotting-results",
        action="store_true",
        help="Skip plotting the resulting Ux-Strings. "
        "Useful when benchmarking.",
        default=False,
        required=False,
    )

    benchmark_args(parser=parser)

    argcomplete.autocomplete(parser)
    args = parser.parse_args(explicit_args)
    if args.benchmark_json is not None:
        args.benchmark = True
    return args


def main(explicit_args: list[str] | None = None):
    signal.signal(signal.SIGINT, sigint_handler)

    args = parse_arguments(explicit_args)

    compute_module = init_compute_module(
        device_path=args.device_path,
        variant=args.variant,
        reset_on_launch=args.reset_on_launch,
    )

    command_value = Commands[args.command]

    input_buffer = bytes()
    if (
        command_value == Commands.add
        or command_value == Commands.sub
        or command_value == Commands.mul
        or command_value == Commands.div
    ):
        input_buffer = create_input_buffer(
            values=[args.argument_a, args.argument_b],
            buffer_size=compute_module.INPUT_BUFFER_SIZE_BYTES,
        )
    elif command_value == Commands.sample:
        input_buffer = create_input_buffer(
            values=[args.count],
            buffer_size=compute_module.INPUT_BUFFER_SIZE_BYTES,
        )

    if args.benchmark:
        # One command runs the kernel --iterations times on the device, so
        # the host's overhead is paid once, not once per iteration.
        try:
            compute_module.write_input_buffer(input_buffer)
            device_time = run_and_measure_device(
                compute_module=compute_module,
                command_value=encode_command_register(
                    command_id=command_value,
                    iterations=args.iterations,
                ),
            )
            result_buffer = compute_module.read_output_buffer()
        except Exception as e:
            sys.exit(
                f"\n[Error] An error occurred while calculating: \n"
                f"{e}\n"
                f"Aborting.",
            )
        finally:
            if args.stop_on_exit:
                deinit_compute_module(compute_module=compute_module)

        print(
            f"Benchmark: {args.iterations} iteration(s), "
            f"total device time {device_time * 1000:.3f} ms, "
            f"per iteration {device_time / args.iterations * 1000:.4f} ms"
        )
        if args.benchmark_json is not None:
            write_benchmark_json(
                path=args.benchmark_json,
                command=Commands(command_value).name,
                iterations=args.iterations,
                seconds=device_time,
            )
    else:
        # Run the calculation and get the results
        result_buffer = run_and_get_results(
            compute_module=compute_module,
            command_value=command_value,
            input_buffer=input_buffer,
            stop_on_exit=args.stop_on_exit,
            verbose=True,
        )

    if (
        command_value == Commands.add
        or command_value == Commands.sub
        or command_value == Commands.mul
        or command_value == Commands.div
    ):
        dists = parse_output_buffer(
            buffer=result_buffer,
            expected_output_count=1,
        )
        print_output_values(
            values=dists,
            value_labels=[args.command],
            skip_printing=args.skip_printing_results,
            skip_plotting=args.skip_plotting_results,
        )
    elif command_value == Commands.sample:
        samples = unpack_floats(
            byte_buffer=result_buffer,
            count=args.count,
        )

        if not args.skip_printing_results:
            for i, sample in enumerate(samples):
                print(f"{i:>3}: {sample}")


if __name__ == "__main__":
    main()
