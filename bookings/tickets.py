from io import BytesIO

from django.utils import timezone
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A6, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

QR_SIZE = 40 * mm


def render_ticket_pdf(ticket):
    booking = ticket.booking
    seat = booking.seat
    event = seat.event
    width, height = landscape(A6)

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(width, height))
    pdf.setTitle(f"Ticket {ticket.code}")

    pdf.setFont("Helvetica-Bold", 15)
    pdf.drawString(10 * mm, height - 15 * mm, event.title[:38])

    starts_at = timezone.localtime(event.starts_at)
    details = [
        f"Venue: {event.venue}",
        f"Date: {starts_at:%d %b %Y, %I:%M %p}",
        f"Seat: {seat.section}, row {seat.row}, number {seat.number}",
        f"Holder: {booking.user.get_full_name() or booking.user.username}",
        f"Price: Rs. {seat.price:,.2f}",
    ]
    pdf.setFont("Helvetica", 10)
    y = height - 26 * mm
    for line in details:
        pdf.drawString(10 * mm, y, line)
        y -= 6 * mm

    pdf.setFont("Helvetica", 7)
    pdf.drawString(10 * mm, 8 * mm, f"Ticket code: {ticket.code}")

    qr = QrCodeWidget(str(ticket.code))
    x1, y1, x2, y2 = qr.getBounds()
    drawing = Drawing(
        QR_SIZE, QR_SIZE, transform=[QR_SIZE / (x2 - x1), 0, 0, QR_SIZE / (y2 - y1), 0, 0]
    )
    drawing.add(qr)
    renderPDF.draw(drawing, pdf, width - QR_SIZE - 8 * mm, (height - QR_SIZE) / 2)

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
