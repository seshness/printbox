# Connect to Printbox over Tailscale

![Diátaxis category: How-to guide](https://img.shields.io/badge/Di%C3%A1taxis-How--to%20guide-green)
<!-- Diátaxis: https://diataxis.fr/ -->

Connect your computer to the same Tailscale tailnet as Printbox. Your Tailscale
account needs permission to print on TCP 631. Use `printbox1` or `printbox2`
depending on which box you want to send the document to.

## Add the printer on macOS

Open **System Settings → Printers & Scanners → Add Printer, Scanner, or Fax**
and select the **IP** tab. Enter these settings and click **Add**.

| Field | Value |
| --- | --- |
| Address | `printbox1` |
| Protocol | Internet Printing Protocol (IPP) |
| Queue | `printers/letters` |
| Name | `Printbox 1` |
| Use | AirPrint if offered |

If the short name does not resolve, enter the appliance's full Tailscale DNS
name or Tailscale IPv4 address. Send a one-page test document and confirm it
prints. [Apple's printer setup guide](https://support.apple.com/guide/mac-help/add-and-manage-printers-mh14004/mac)

## Add the printer on iPhone or iPad

Use an AirPrint configuration profile to add Printbox by address over
Tailscale. This setup still needs a test print from an iPhone on the tailnet.

1. In Apple Configurator on a Mac, choose **File → New Profile**, name it
   `Printbox AirPrint`, and add an **AirPrint** payload.
2. Enter the appliance's full Tailscale DNS name or Tailscale IP address.
   Set the port to `631` and the resource path to `printers/letters`.
   Leave **Use TLS** off for the standard Printbox IPP setup over Tailscale.
   [Apple's AirPrint profile settings](https://support.apple.com/guide/deployment/dep3b4cf515/web)
3. Save the `.mobileconfig` file and open it on the iPhone or iPad. In
   **Settings → Profile Downloaded**, tap **Install**.
   [Apple's profile installation instructions](https://support.apple.com/102400)
4. Connect Tailscale, open a document, and choose **Share → Print**. Select
   the Printbox printer and send a one-page test.
   [Apple's iPhone and iPad print instructions](https://support.apple.com/109349)

## Connect from another IPP client

Use `ipp://printbox1:631/printers/letters`. From a Mac or Linux computer with
CUPS command-line tools, check the queue and submit a test PDF.

```sh
lpstat -h printbox1:631 -p letters
lp -h printbox1:631 -d letters test.pdf
```

If you cannot reach TCP 631, check Tailscale access and ask the operator to
confirm that the CUPS listener was deployed over the tailnet. If the server
responds but `letters` is missing, check that the USB printer has been set up
on the appliance. [Appliance deployment guide](deployment.md#tailnet-access)
