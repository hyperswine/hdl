// Read the second FTDI interface of a Sipeed debugger already forwarding
// UART at 115200. No baud changes, kernel driver detach or device reset.
#include <libusb.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

static int capture(libusb_device_handle *handle, const struct libusb_interface_descriptor *uart) {
    const struct libusb_endpoint_descriptor *in = NULL;
    for (int j = 0; j < uart->bNumEndpoints; j++) {
        const struct libusb_endpoint_descriptor *ep = &uart->endpoint[j];
        if ((ep->bEndpointAddress & LIBUSB_ENDPOINT_IN) &&
            (ep->bmAttributes & LIBUSB_TRANSFER_TYPE_MASK) == LIBUSB_TRANSFER_TYPE_BULK)
            in = ep;
    }
    unsigned char buf[512];
    if (!in || in->wMaxPacketSize <= 2 || in->wMaxPacketSize > sizeof buf) return 1;
    int rc = libusb_claim_interface(handle, uart->bInterfaceNumber);
    if (rc) {
        fprintf(stderr, "Cannot claim UART interface (%s)\n", libusb_error_name(rc));
        return 1;
    }
    // Read a single packet each time. The first two bytes carry FTDI status.
    int total = 0;
    const time_t end = time(NULL) + 25;
    while (total < 180300 && time(NULL) < end) {
        int n = 0;
        rc = libusb_bulk_transfer(handle, in->bEndpointAddress, buf, in->wMaxPacketSize, &n, 1500);
        if (rc) {
            fprintf(stderr, "USB read failed (%s)\n", libusb_error_name(rc));
            break;
        }
        if (n <= 2) continue;
        if (fwrite(buf + 2, 1, n - 2, stdout) != (size_t)(n - 2)) break;
        total += n - 2;
    }
    libusb_release_interface(handle, uart->bInterfaceNumber);
    fprintf(stderr, "Captured %d UART bytes\n", total);
    return total < 180300 || fflush(stdout) != 0;
}

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "Usage: usb_capture FTDI_SERIAL > raw.bin\n");
        return 2;
    }
    libusb_context *ctx = NULL;
    if (libusb_init(&ctx)) return 1;
    libusb_device **devices = NULL;
    ssize_t count = libusb_get_device_list(ctx, &devices);
    int result = 1, found = 0;
    for (ssize_t i = 0; i < count; i++) {
        struct libusb_device_descriptor d;
        if (libusb_get_device_descriptor(devices[i], &d) ||
            d.idVendor != 0x0403 || d.idProduct != 0x6010 || !d.iSerialNumber) continue;
        libusb_device_handle *handle = NULL;
        if (libusb_open(devices[i], &handle)) continue;
        unsigned char serial[128] = {0};
        if (libusb_get_string_descriptor_ascii(handle, d.iSerialNumber, serial, sizeof serial - 1) > 0 &&
            !strcmp((char *)serial, argv[1])) {
            found = 1;
            struct libusb_config_descriptor *config = NULL;
            if (!libusb_get_active_config_descriptor(devices[i], &config)) {
                if (config->bNumInterfaces == 2 && config->interface[1].num_altsetting > 0)
                    result = capture(handle, &config->interface[1].altsetting[0]);
                libusb_free_config_descriptor(config);
            }
        }
        libusb_close(handle);
        if (found) break;
    }
    if (devices) libusb_free_device_list(devices, 1);
    libusb_exit(ctx);
    if (!found) fprintf(stderr, "No accessible FTDI 2232 with that serial number\n");
    return result;
}
