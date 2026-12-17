/*
 * To change this license header, choose License Headers in Project Properties.
 * To change this template file, choose Tools | Templates
 * and open the template in the editor.
 */
package face_detection;

import com.itextpdf.io.image.ImageDataFactory;
import com.itextpdf.kernel.geom.PageSize;
import com.itextpdf.kernel.pdf.PdfDocument;
import com.itextpdf.kernel.pdf.PdfWriter;
import com.itextpdf.layout.Document;
import com.itextpdf.layout.borders.Border;
import com.itextpdf.layout.element.Cell;
import com.itextpdf.layout.element.Image;
import com.itextpdf.layout.element.Paragraph;
import com.itextpdf.layout.element.Table;
import com.itextpdf.layout.property.HorizontalAlignment;
import com.itextpdf.layout.property.TextAlignment;
import com.itextpdf.layout.property.UnitValue;

import java.awt.Desktop;
import java.io.File;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.io.IOException;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import order_application_java.PopulateCart;
import org.json.JSONObject;

/**
 *
 * @author Aditya
 */
public class PrintReceipt 
{
    private double totalPrice;
    
    public void setTotalPrice(double price)
    {
        totalPrice = price;
    }
    
    public double getTotalPrice()
    {
        return totalPrice;
    }
    
    public void printReceipt(String username, String path, JSONObject ev) throws IOException, SQLException 
    {
        PdfWriter writer = new PdfWriter(path);
        PdfDocument pdf = new PdfDocument(writer);
        Document doc = new Document(pdf, PageSize.A4);

        // iText 5 constructor order: (left, right, top, bottom) -> (25f, 18f, 18f, 5f)
        // iText 7 setMargins order: (top, right, bottom, left) -> (18f, 18f, 5f, 25f)
        doc.setMargins(18f, 18f, 5f, 25f);

        addLogo(doc);
        letterHead(doc);
        beneficiary(doc, username);
        table(doc, username);
        signature(doc, ev);

        doc.close();       
    }
   
    public void beneficiary(Document doc, String username) throws IOException
    {
        DateTimeFormatter dtf = DateTimeFormatter.ofPattern("yyyy/MM/dd HH:mm:ss");
        LocalDateTime now = LocalDateTime.now();
        Paragraph text = new Paragraph(dtf.format(now)+"\n\nDear "+username+",\n"+"Here is the receipt for items you ordered:\n\n");
        doc.add(text);
    }
    
    public void letterHead(Document doc) throws IOException
    {
        Paragraph headerText = new Paragraph("BuyGrand \n 12/A, First Road, Park Drive, Sri Lanka \n sales@buygrand.com\n\n");
        headerText.setTextAlignment(TextAlignment.CENTER);
        doc.add(headerText);
    }
    
    public void addLogo(Document doc) throws IOException
    {
        Image image = new Image(ImageDataFactory.create("Logo.png"));
        image.setHorizontalAlignment(HorizontalAlignment.CENTER);
        doc.add(image);
    }
    
    public Table headerRow(Table table)
    {
        String[] cols = {"Product ID","Product Description","Quantity","Unit Price", "Total Price"};
        
        for (String col : cols) 
        {
            Cell cell = new Cell().add(new Paragraph(col));
            table.addHeaderCell(cell);
        }
        
        return table;
    }
    
    public Table getData(String username, Table table) throws SQLException
    {
        PopulateCart pc = new PopulateCart();
        ResultSet rs = pc.populate(username);
        
        String [][] data = new String [pc.getRowCount(username)][5];
        int rowCount = 0;
        
        while(rs.next())
        {
            data[rowCount][0] = rs.getString(1);
            data[rowCount][1] = rs.getString(2);
            data[rowCount][2] = Integer.toString(rs.getInt(3));
            data[rowCount][3] = Double.toString(rs.getDouble(3));
            data[rowCount][4] = Double.toString(rs.getDouble(3));
            rowCount++;
        }
        
        return fillRows(username,rowCount,data,table);
    }
    
    public Table fillRows(String username, int rowCount,String [][]data, Table table)
    {
        double totalPrice  = 0;
        
        for (int i = 0; i < rowCount; i++) 
        {
            for(int j = 0; j < 5; j++)
            {
                String cellValue = (data[i][j] != null) ? data[i][j] : "";
                Cell cell = new Cell().add(new Paragraph(cellValue));
                cell.setBorder(Border.NO_BORDER);
                table.addCell(cell);
                
                if(j==4)
                {
                    totalPrice+= Double.parseDouble(data[i][j]);
                }
            }
        }
        
        for (int k = 0; k < 5; k++) 
        {
            table.addCell(new Cell().add(new Paragraph("")).setBorder(Border.NO_BORDER));
        }
        
        this.setTotalPrice(totalPrice);       
        return table;
    }
    
    public Table footerRow(Table table)
    {
        for (int i = 0; i < 3; i++) 
        {
            Cell blankCell = new Cell().add(new Paragraph(""));
            blankCell.setBorder(Border.NO_BORDER);
            table.addCell(blankCell);
        }

        Cell subtotalDesc = new Cell().add(new Paragraph("Sub Total:"));
        Cell subtotalValue = new Cell().add(new Paragraph(Double.toString(this.getTotalPrice())));

        subtotalDesc.setBorder(Border.NO_BORDER);
        subtotalValue.setBorder(Border.NO_BORDER);

        table.addCell(subtotalDesc);
        table.addCell(subtotalValue);

        return table;
    }
    
    public void table(Document doc, String username) throws FileNotFoundException, IOException, SQLException
    {
        Table table = new Table(5);
        
        table = headerRow(table);
        table = getData(username,table);
        table = footerRow(table);
        
        doc.add(table);
    }
    
    public void signature(Document doc, JSONObject ev) throws IOException
    {
        doc.add(new Paragraph(String.format(java.util.Locale.ROOT,
            "Face verification: %s | user %s | %s | evidence attached",
            ev.getString("status"), ev.getString("user_id"), ev.getString("verified_at"))));
        doc.close();
    }
}